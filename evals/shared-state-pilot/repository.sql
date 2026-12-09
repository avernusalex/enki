BEGIN;

ALTER TABLE memory.task
  ALTER COLUMN milestone_id DROP NOT NULL,
  DROP CONSTRAINT task_status_check,
  ADD CONSTRAINT task_status_check CHECK (status IN ('todo','in_progress','blocked','done','deleted')),
  ADD COLUMN record jsonb,
  ADD COLUMN import_source_record jsonb,
  ADD COLUMN record_branch text,
  ADD COLUMN record_revision text,
  ADD COLUMN record_ref text;
CREATE OR REPLACE VIEW api.tasks AS SELECT * FROM memory.task;

CREATE TABLE memory.repository_task_alias (
  project text NOT NULL,
  key text NOT NULL,
  task_id text NOT NULL,
  request jsonb NOT NULL,
  PRIMARY KEY (project,key),
  FOREIGN KEY (project,task_id) REFERENCES memory.task(project,id)
);
CREATE INDEX repository_task_alias_target ON memory.repository_task_alias(project,task_id);

CREATE TABLE memory.repository_document (
  project text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('milestone','state','claim','archive')),
  key text NOT NULL,
  version integer NOT NULL,
  data jsonb NOT NULL,
  PRIMARY KEY (project,kind,key,version)
);

CREATE TABLE memory.repository_operation (
  project text NOT NULL,
  operation uuid NOT NULL,
  request jsonb NOT NULL,
  receipt jsonb NOT NULL,
  PRIMARY KEY (project,operation)
);

GRANT SELECT, INSERT ON memory.repository_task_alias,memory.repository_document,
  memory.repository_operation TO pilot_gateway;

-- Native cards have a validated history. Legacy pilot RPCs may still manage
-- older rows, but must never independently change a native card's status.
CREATE FUNCTION memory.guard_native_task()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, memory, pg_temp AS $$
BEGIN
  IF OLD.record IS NOT NULL AND NEW.record IS NOT DISTINCT FROM OLD.record
    AND (NEW.status,NEW.version) IS DISTINCT FROM (OLD.status,OLD.version) THEN
    RAISE SQLSTATE 'PT409' USING MESSAGE = 'Use the native task operation for this task';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER guard_native_task BEFORE UPDATE ON memory.task
FOR EACH ROW EXECUTE FUNCTION memory.guard_native_task();

CREATE FUNCTION memory.native_task_card(p text, task_id text, alias_key text)
RETURNS jsonb LANGUAGE sql STABLE SET search_path = pg_catalog, memory, pg_temp AS $$
  SELECT jsonb_build_object(
    'kind','task','id',t.id,'key',coalesce(alias_key,keys.aliases->>0,t.id),
    'version',t.version,'data',t.record,'aliases',keys.aliases,
    'branch',t.record_branch,'revision',t.record_revision,'evidence_ref',t.record_ref
  )
  FROM memory.task AS t
  CROSS JOIN LATERAL (
    SELECT coalesce(jsonb_agg(a.key ORDER BY a.key), '[]'::jsonb) AS aliases
    FROM memory.repository_task_alias AS a WHERE a.project=t.project AND a.task_id=t.id
  ) AS keys
  WHERE t.project=p AND t.id=task_id AND t.record IS NOT NULL
$$;

CREATE FUNCTION api.repository_read(p text)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, memory, pg_temp AS $$
  SELECT jsonb_build_object(
    'tasks', coalesce((
      SELECT jsonb_agg(memory.native_task_card(p,t.id,NULL) ORDER BY t.id)
      FROM memory.task AS t WHERE t.project=p AND t.record IS NOT NULL
    ),'[]'::jsonb),
    'documents', coalesce((
      SELECT jsonb_agg(jsonb_build_object('kind',d.kind,'key',d.key,'version',d.version,'data',d.data)
                       ORDER BY d.kind,d.key)
      FROM (
        SELECT DISTINCT ON (kind,key) kind,key,version,data
        FROM memory.repository_document WHERE project=p ORDER BY kind,key,version DESC
      ) AS d
    ),'[]'::jsonb)
  )
$$;

CREATE FUNCTION memory.validate_native_task(record_data jsonb)
RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, memory, pg_temp AS $$
DECLARE
  fields text[] := ARRAY['schema_version','id','title','description','acceptance_criteria','milestone',
                        'status','created_at','updated_at','verification','history'];
  event_fields text[] := ARRAY['timestamp','from','to','flow','run_id','reason','verification'];
  event jsonb;
  previous jsonb;
BEGIN
  IF jsonb_typeof(record_data) IS DISTINCT FROM 'object'
    OR NOT record_data ?& fields OR record_data - fields <> '{}'
    OR record_data->'schema_version' IS DISTINCT FROM '1'
    OR coalesce(record_data->>'id','') !~ '^T-([0-9]{3}|[1-9][0-9]{3,})$'
    OR record_data->>'id' = 'T-000'
    OR coalesce(record_data->>'title','') !~ '[^[:space:]]'
    OR coalesce(record_data->>'description','') !~ '[^[:space:]]'
    OR jsonb_typeof(record_data->'title') <> 'string'
    OR jsonb_typeof(record_data->'description') <> 'string'
    OR jsonb_typeof(record_data->'milestone') NOT IN ('string','null')
    OR jsonb_typeof(record_data->'acceptance_criteria') <> 'array'
    OR jsonb_typeof(record_data->'verification') <> 'array'
    OR jsonb_typeof(record_data->'history') <> 'array' THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Malformed native task card';
  END IF;
  IF jsonb_array_length(record_data->'acceptance_criteria')=0
    OR jsonb_array_length(record_data->'history')=0
    OR EXISTS (
      SELECT 1 FROM jsonb_array_elements(record_data->'acceptance_criteria') AS c(value)
      WHERE jsonb_typeof(c.value)<>'string' OR (c.value #>> '{}') !~ '[^[:space:]]'
    ) THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Task needs criteria and history';
  END IF;
  FOR event IN SELECT value FROM jsonb_array_elements(record_data->'history') LOOP
    IF jsonb_typeof(event) <> 'object' OR NOT event ?& event_fields OR event - event_fields <> '{}'
      OR coalesce(event->>'timestamp','') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]+)?(Z|[+]00:00)$'
      OR coalesce(event->>'to','') NOT IN ('todo','in_progress','blocked','done','deleted')
      OR jsonb_typeof(event->'reason') <> 'string'
      OR jsonb_typeof(event->'verification') <> 'array' THEN
      RAISE SQLSTATE 'PT400' USING MESSAGE = 'Malformed native task event';
    END IF;
    PERFORM (event->>'timestamp')::timestamptz;
    IF EXISTS (
      SELECT 1 FROM jsonb_array_elements(event->'verification') AS v(value)
      WHERE jsonb_typeof(v.value)<>'string' OR (v.value #>> '{}') !~ '[^[:space:]]'
    ) THEN
      RAISE SQLSTATE 'PT400' USING MESSAGE = 'Malformed verification entries';
    END IF;
    IF previous IS NULL THEN
      IF event->>'to'<>'todo' OR event->'from'<>'null' OR event->'flow'<>'null'
        OR event->'run_id'<>'null' OR event->>'reason'<>'' OR event->'verification'<>'[]' THEN
        RAISE SQLSTATE 'PT400' USING MESSAGE = 'Invalid native task creation event';
      END IF;
    ELSE
      IF event->'from' IS DISTINCT FROM previous->'to'
        OR (event->>'timestamp')::timestamptz < (previous->>'timestamp')::timestamptz THEN
        RAISE SQLSTATE 'PT400' USING MESSAGE = 'Task history must be chronological and continuous';
      END IF;
      IF event->>'to'='deleted' THEN
        IF previous->>'to' NOT IN ('todo','blocked','done') OR event->'flow'<>'null'
          OR event->'run_id'<>'null' OR event->>'reason'<>'' OR event->'verification'<>previous->'verification' THEN
          RAISE SQLSTATE 'PT409' USING MESSAGE = 'Invalid task deletion';
        END IF;
      ELSIF coalesce(event->>'flow','') NOT IN ('fix','full','iac','code')
        OR coalesce(event->>'run_id','') !~ '[^[:space:]]' THEN
        RAISE SQLSTATE 'PT400' USING MESSAGE = 'Task transition needs a flow and run ID';
      ELSIF event->>'to'='in_progress' THEN
        IF previous->>'to' NOT IN ('todo','blocked') OR event->'verification'<>'[]' THEN
          RAISE SQLSTATE 'PT409' USING MESSAGE = 'Invalid task claim';
        END IF;
      ELSIF event->>'to' IN ('done','blocked') THEN
        IF previous->>'to'<>'in_progress' OR event->'flow' IS DISTINCT FROM previous->'flow'
          OR event->'run_id' IS DISTINCT FROM previous->'run_id'
          OR (event->>'to'='done' AND event->'verification'='[]')
          OR (event->>'to'='blocked' AND event->>'reason' !~ '[^[:space:]]') THEN
          RAISE SQLSTATE 'PT409' USING MESSAGE = 'Outcome must match the active task run and include evidence';
        END IF;
      ELSE
        RAISE SQLSTATE 'PT409' USING MESSAGE = 'Invalid task lifecycle transition';
      END IF;
    END IF;
    previous := event;
  END LOOP;
  IF record_data->'created_at' IS DISTINCT FROM record_data->'history'->0->'timestamp'
    OR record_data->'updated_at' IS DISTINCT FROM previous->'timestamp'
    OR record_data->'status' IS DISTINCT FROM previous->'to'
    OR record_data->'verification' IS DISTINCT FROM previous->'verification' THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Task fields must match its history';
  END IF;
EXCEPTION WHEN invalid_datetime_format OR datetime_field_overflow THEN
  RAISE SQLSTATE 'PT400' USING MESSAGE = 'Invalid native task timestamp';
END $$;

CREATE FUNCTION api.repository_apply(
  p text, operation uuid, action text, key text, expected integer, data jsonb
)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, memory, pg_temp AS $$
DECLARE
  previous memory.repository_operation;
  alias_row memory.repository_task_alias;
  task_row memory.task;
  card jsonb;
  original jsonb;
  task_id text;
  parent text;
  next_number text;
  card_status text;
  old_version integer;
  branch text;
  request_body jsonb;
  result jsonb;
BEGIN
  IF coalesce(p,'') !~ '[^[:space:]]' OR operation IS NULL
    OR coalesce(key,'') !~ '[^[:space:]]' OR expected IS NULL OR expected < 0
    OR jsonb_typeof(data) IS DISTINCT FROM 'object' THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Repository write needs project, operation, key, version and object data';
  END IF;
  request_body := jsonb_build_object('action',action,'key',key,'expected',expected,'data',data);
  PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('repository-operation',p,operation)::text,0));
  SELECT * INTO previous FROM memory.repository_operation AS o WHERE o.project=p AND o.operation=repository_apply.operation;
  IF FOUND THEN
    IF previous.request IS DISTINCT FROM request_body THEN
      RAISE SQLSTATE 'PT409' USING MESSAGE = 'Repository operation ID was reused with a different payload';
    END IF;
    RETURN previous.receipt;
  END IF;
  IF action IN ('milestone','state','claim','archive') THEN
    IF action IN ('milestone','state') AND (jsonb_typeof(data->'body') IS DISTINCT FROM 'string'
      OR coalesce(data->>'body','') !~ '[^[:space:]]') THEN
      RAISE SQLSTATE 'PT400' USING MESSAGE = 'Milestone or state body must be nonempty text';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('repository-document',p,action,key)::text,0));
    SELECT coalesce(max(d.version),0) INTO old_version FROM memory.repository_document AS d
    WHERE d.project=p AND d.kind=action AND d.key=repository_apply.key;
    IF old_version<>expected THEN
      RAISE SQLSTATE 'PT409' USING MESSAGE = 'Repository document version conflict';
    END IF;
    IF action='milestone' THEN
      INSERT INTO memory.milestone(project,id,goal,acceptance)
      VALUES (p,key,coalesce(nullif(btrim(data->>'title'),''),key),data->>'body')
      ON CONFLICT (project,id) DO UPDATE SET goal=excluded.goal, acceptance=excluded.acceptance;
    ELSIF action='claim' THEN
      IF coalesce(data->>'claim','') !~ '[^[:space:]]' OR coalesce(data->>'source','') !~ '[^[:space:]]'
         OR coalesce(data->>'revision','') !~ '^([0-9a-f]{40}|[0-9a-f]{64})$'
         OR coalesce(data->>'sha256','') !~ '^[0-9a-f]{64}$' THEN
        RAISE SQLSTATE 'PT400' USING MESSAGE = 'A shared claim needs source text, evidence and a Git revision';
      END IF;
      PERFORM api.publish(p,'coordinator-' || encode(sha256(convert_to(key,'UTF8')),'hex'),expected,
        'finding','project','',data->>'claim',data->>'source' || ' (sha256=' || (data->>'sha256') || ')',
        data->>'revision','enki project knowledge','observed');
    END IF;
    INSERT INTO memory.repository_document(project,kind,key,version,data)
    VALUES (p,action,key,expected+1,data);
    result := jsonb_build_object('kind',action,'id',key,'key',key,'version',expected+1,'data',data);
  ELSIF action='task-create' THEN
    IF expected<>0 OR key !~ '^T-[1-9][0-9]{20,}$' THEN
      RAISE SQLSTATE 'PT400' USING MESSAGE = 'A new task needs version zero and a provisional task ID';
    END IF;
    card := data->'record';
    original := data->'original';
    PERFORM memory.validate_native_task(card);
    parent := card->>'milestone';
    card_status := card->>'status';
    IF original IS NULL THEN
      IF card_status<>'todo' OR jsonb_array_length(card->'history')<>1 OR card->>'id'<>key THEN
        RAISE SQLSTATE 'PT400' USING MESSAGE = 'A new task must start in todo';
      END IF;
    ELSE
      PERFORM memory.validate_native_task(original);
      IF original->>'status'='in_progress' THEN
        IF card_status<>'blocked'
          OR card - ARRAY['id','milestone','status','updated_at','verification','history']
             IS DISTINCT FROM original - ARRAY['id','milestone','status','updated_at','verification','history']
          OR (card->'history') - (jsonb_array_length(card->'history')-1) IS DISTINCT FROM original->'history' THEN
          RAISE SQLSTATE 'PT409' USING MESSAGE = 'An imported active attempt may only append a blocked transition';
        END IF;
      ELSIF card - ARRAY['id','milestone'] IS DISTINCT FROM original - ARRAY['id','milestone'] THEN
        RAISE SQLSTATE 'PT409' USING MESSAGE = 'The imported task does not match its original record';
      END IF;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('repository-task-number',p)::text,0));
    SELECT * INTO alias_row FROM memory.repository_task_alias AS a WHERE a.project=p AND a.key=repository_apply.key;
    IF FOUND THEN
      IF alias_row.request IS DISTINCT FROM data THEN
        RAISE SQLSTATE 'PT409' USING MESSAGE = 'This task source already has a different imported record';
      END IF;
      task_id := alias_row.task_id;
    ELSE
      IF original IS NOT NULL THEN
        SELECT t.id INTO task_id FROM memory.task AS t
        WHERE t.project=p AND t.import_source_record=original
          AND t.record->>'milestone' IS NOT DISTINCT FROM parent
        ORDER BY t.id LIMIT 1;
      END IF;
      IF task_id IS NULL THEN
        IF parent IS NOT NULL AND NOT EXISTS (
          SELECT 1 FROM memory.milestone AS m WHERE (m.project,m.id)=(p,parent)
        ) THEN
          RAISE SQLSTATE 'PT409' USING MESSAGE = 'Milestone has not been published';
        END IF;
        SELECT (coalesce(max(substring(t.id FROM 3)::numeric),0)+1)::text INTO next_number
        FROM memory.task AS t WHERE t.project=p AND t.id ~ '^T-[0-9]+$';
        task_id := 'T-' || lpad(next_number,greatest(3,length(next_number)),'0');
        INSERT INTO memory.task(project,id,milestone_id,title,acceptance,status,record,import_source_record)
        VALUES (p,task_id,parent,card->>'title',card->>'acceptance_criteria',card_status,
                jsonb_set(card,'{id}',to_jsonb(task_id)),original);
      END IF;
      INSERT INTO memory.repository_task_alias(project,key,task_id,request) VALUES (p,key,task_id,data);
    END IF;
    result := memory.native_task_card(p,task_id,key);
  ELSIF action='task-update' THEN
    card := data->'record';
    PERFORM memory.validate_native_task(card);
    SELECT a.task_id INTO task_id FROM memory.repository_task_alias AS a WHERE a.project=p AND a.key=repository_apply.key;
    task_id := coalesce(task_id,key);
    SELECT * INTO task_row FROM memory.task AS t WHERE (t.project,t.id)=(p,task_id) FOR UPDATE;
    IF NOT FOUND OR task_row.record IS NULL THEN
      RAISE SQLSTATE 'PT404' USING MESSAGE = 'Native task not found';
    END IF;
    IF task_row.version<>expected THEN
      RAISE SQLSTATE 'PT409' USING MESSAGE = 'Task version conflict';
    END IF;
    IF card->>'id' NOT IN (task_id,key)
      OR card - ARRAY['id','status','updated_at','verification','history']
         IS DISTINCT FROM task_row.record - ARRAY['id','status','updated_at','verification','history']
      OR (card->'history') - (jsonb_array_length(card->'history')-1) IS DISTINCT FROM task_row.record->'history' THEN
      RAISE SQLSTATE 'PT409' USING MESSAGE = 'An update may only append one transition to the current task history';
    END IF;
    card_status := card->>'status';
    branch := task_row.record_branch;
    IF card_status='in_progress' THEN
      branch := data->>'branch';
      IF coalesce(branch,'') !~ '[^[:space:]]' THEN
        RAISE SQLSTATE 'PT400' USING MESSAGE = 'A native task claim requires a branch';
      END IF;
    ELSIF card_status='done' THEN
      IF coalesce(branch,'') !~ '[^[:space:]]' OR data->>'branch' IS DISTINCT FROM branch
        OR data->>'evidence_ref' IS DISTINCT FROM ('refs/heads/' || branch)
        OR coalesce(data->>'revision','') !~ '^([0-9a-f]{40}|[0-9a-f]{64})$' THEN
        RAISE SQLSTATE 'PT409' USING MESSAGE = 'Task completion requires a published revision of the active run branch';
      END IF;
    END IF;
    UPDATE memory.task AS t
    SET record=jsonb_set(card,'{id}',to_jsonb(task_id)), record_branch=branch, status=card_status,
        record_revision=CASE WHEN card_status='done' THEN data->>'revision' ELSE t.record_revision END,
        record_ref=CASE WHEN card_status='done' THEN data->>'evidence_ref' ELSE t.record_ref END,
        version=expected+1
    WHERE (t.project,t.id)=(p,task_id);
    result := memory.native_task_card(p,task_id,key);
  ELSIF action='approve_adr' THEN
    result := to_jsonb(api.approve_adr(p,key,expected,data->>'decision',data->>'approval_ref',data->>'approver'));
  ELSIF action='publish_knowledge' THEN
    result := jsonb_build_object('key',key,'kind',data->>'kind','version',api.publish(
      p,key,expected,data->>'kind',data->>'scope',data->>'branch',data->>'body',data->>'source',
      data->>'revision','enki memory put',data->>'disposition'));
  ELSE
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Unknown repository write action';
  END IF;
  INSERT INTO memory.repository_operation(project,operation,request,receipt)
  VALUES (p,operation,request_body,result);
  RETURN result;
END $$;

CREATE OR REPLACE FUNCTION api.context(p text, task_key text)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, memory, pg_temp AS $$
  SELECT jsonb_build_object('task',to_jsonb(t),'milestone',to_jsonb(m),
    'run',to_jsonb(r),'checkpoint',to_jsonb(e)) FROM memory.task t
  LEFT JOIN memory.milestone m ON (t.project,t.milestone_id)=(m.project,m.id)
  LEFT JOIN LATERAL (SELECT * FROM memory.run WHERE project=p AND task_id=t.id ORDER BY started DESC LIMIT 1) r ON true
  LEFT JOIN LATERAL (SELECT * FROM memory.event WHERE project=p AND run_id=r.id ORDER BY version DESC LIMIT 1) e ON true
  WHERE t.project=p AND t.id=coalesce((
    SELECT a.task_id FROM memory.repository_task_alias AS a WHERE a.project=p AND a.key=task_key
  ),task_key)
$$;

ALTER FUNCTION memory.native_task_card(text,text,text) OWNER TO pilot_gateway;
ALTER FUNCTION memory.validate_native_task(jsonb) OWNER TO pilot_gateway;
ALTER FUNCTION api.repository_read(text) OWNER TO pilot_gateway;
ALTER FUNCTION api.repository_apply(text,uuid,text,text,integer,jsonb) OWNER TO pilot_gateway;
REVOKE EXECUTE ON FUNCTION memory.guard_native_task(),memory.native_task_card(text,text,text),
  memory.validate_native_task(jsonb),api.repository_read(text),
  api.repository_apply(text,uuid,text,text,integer,jsonb) FROM PUBLIC,pilot_client;
GRANT EXECUTE ON FUNCTION api.repository_read(text),
  api.repository_apply(text,uuid,text,text,integer,jsonb) TO pilot_client;

NOTIFY pgrst, 'reload schema';
COMMIT;
