BEGIN;

CREATE ROLE pilot_gateway NOLOGIN;
GRANT USAGE, CREATE ON SCHEMA api, memory TO pilot_gateway;

ALTER TABLE memory.task ADD COLUMN required_knowledge text[] NOT NULL DEFAULT '{}';
CREATE OR REPLACE VIEW api.tasks AS SELECT * FROM memory.task;

CREATE TABLE memory.task_completion (
  project text NOT NULL,
  event_id uuid NOT NULL,
  request jsonb NOT NULL,
  response jsonb NOT NULL,
  PRIMARY KEY (project, event_id),
  FOREIGN KEY (project, event_id) REFERENCES memory.event(project, id)
);

CREATE TABLE memory.knowledge_approval (
  project text NOT NULL,
  id text NOT NULL,
  version integer NOT NULL,
  approval_ref text NOT NULL CHECK (approval_ref ~ '[^[:space:]]'),
  approver text NOT NULL CHECK (approver ~ '[^[:space:]]'),
  recorded timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (project, id, version),
  FOREIGN KEY (project, id, version) REFERENCES memory.knowledge
);
CREATE VIEW api.approval_history AS SELECT * FROM memory.knowledge_approval;

GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA memory TO pilot_gateway;

ALTER FUNCTION api.publish(text,text,integer,text,text,text,text,text,text,text,text)
  SET SCHEMA memory;
ALTER FUNCTION api.checkpoint(text,uuid,uuid,integer,text,text,text,text,text,boolean)
  SET SCHEMA memory;
DROP FUNCTION api.add_task(text,text,text,text,text);

CREATE FUNCTION api.add_task(
  p text, key text, parent text, title text, acceptance text,
  required_knowledge text[] DEFAULT '{}'
)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  IF required_knowledge IS NULL OR cardinality(required_knowledge) <>
     (SELECT count(DISTINCT id) FROM unnest(required_knowledge) AS ids(id) WHERE id ~ '[^[:space:]]') THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Required knowledge IDs must be unique and nonempty';
  END IF;
  INSERT INTO memory.task(project,id,milestone_id,title,acceptance,required_knowledge)
  VALUES (p,key,parent,title,acceptance,required_knowledge);
END $$;

CREATE FUNCTION api.checkpoint(
  p text, run_key uuid, event_key uuid, expected integer, state text,
  detail text, next_step text, verification text, revision text, dirty boolean
)
RETURNS integer LANGUAGE plpgsql AS $$
BEGIN
  IF state = 'done' AND EXISTS (
    SELECT 1 FROM memory.run AS r JOIN memory.task AS t ON (t.project,t.id)=(r.project,r.task_id)
    WHERE r.project=p AND r.id=run_key AND cardinality(t.required_knowledge)>0
  ) THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Use complete_task for a task with required knowledge';
  END IF;
  RETURN memory.checkpoint(p,run_key,event_key,expected,state,detail,next_step,verification,revision,dirty);
END $$;

CREATE FUNCTION api.publish(
  p text, key text, expected integer, kind text, scope text, branch text,
  body text, source text, revision text, author text, disposition text,
  approval_ref text DEFAULT NULL, approver text DEFAULT NULL
)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
  is_approval boolean := kind = 'adr' AND disposition IN ('accepted', 'superseded');
  new_version integer;
BEGIN
  IF is_approval THEN
    IF coalesce(approval_ref, '') !~ '[^[:space:]]' OR coalesce(approver, '') !~ '[^[:space:]]' THEN
      RAISE SQLSTATE 'PT400' USING MESSAGE = 'An ADR decision needs an explicit approval reference and approver';
    END IF;
  ELSIF approval_ref IS NOT NULL OR approver IS NOT NULL THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Approval fields are for accepted or superseded ADRs';
  END IF;
  new_version := memory.publish(p,key,expected,kind,scope,branch,body,source,revision,author,disposition);
  IF is_approval THEN
    INSERT INTO memory.knowledge_approval(project,id,version,approval_ref,approver)
    VALUES (p,key,new_version,approval_ref,approver);
  END IF;
  RETURN new_version;
END $$;

CREATE FUNCTION api.approve_adr(
  p text, key text, expected integer, decision text, approval_ref text, approver text
)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
  latest memory.knowledge;
BEGIN
  IF decision IS NULL OR decision NOT IN ('accepted','superseded') THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Decision must be accepted or superseded';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array(p,key)::text,0));
  SELECT * INTO latest FROM memory.knowledge WHERE project=p AND id=key ORDER BY version DESC LIMIT 1;
  IF NOT FOUND OR latest.kind <> 'adr' THEN
    RAISE SQLSTATE 'PT404' USING MESSAGE = 'ADR not found';
  END IF;
  IF latest.version IS DISTINCT FROM expected OR
     (decision = 'accepted' AND latest.disposition <> 'proposed') THEN
    RAISE SQLSTATE 'PT409' USING MESSAGE = 'ADR version or pending decision changed';
  END IF;
  IF decision = 'superseded' THEN
    SELECT * INTO latest FROM memory.knowledge
    WHERE project=p AND id=key AND disposition IN ('accepted','superseded')
    ORDER BY version DESC LIMIT 1;
    IF NOT FOUND OR latest.disposition <> 'accepted' THEN
      RAISE SQLSTATE 'PT409' USING MESSAGE = 'No active ADR decision to supersede';
    END IF;
  END IF;
  RETURN api.publish(p,key,expected,latest.kind,latest.scope,latest.branch,latest.body,
                     latest.source,latest.revision,latest.author,decision,approval_ref,approver);
END $$;

CREATE OR REPLACE FUNCTION api.recall(p text, on_branch text, include_other_branches boolean DEFAULT false)
RETURNS SETOF memory.knowledge LANGUAGE sql STABLE AS $$
  SELECT current.* FROM (
    SELECT DISTINCT ON (id) k.* FROM memory.knowledge AS k
    WHERE project=p AND (scope='project' OR branch=on_branch OR include_other_branches)
      AND (kind<>'adr' OR disposition IN ('accepted','superseded'))
    ORDER BY id, version DESC
  ) AS current WHERE disposition<>'superseded'
  ORDER BY id
$$;

CREATE FUNCTION api.complete_task(
  p text, run_key uuid, event_key uuid, expected integer, detail text, verification text,
  revision text, evidence_ref text, publications jsonb DEFAULT '[]'
)
RETURNS jsonb LANGUAGE plpgsql AS $$
DECLARE
  active_run memory.run;
  task_row memory.task;
  saved memory.task_completion;
  request_body jsonb;
  answer jsonb;
  result_batch jsonb := '[]';
  publication jsonb;
  published_version integer;
  completed_version integer;
BEGIN
  IF p IS NULL OR run_key IS NULL OR event_key IS NULL THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Project, run ID and completion event ID are required';
  END IF;
  request_body := jsonb_build_object(
    'run_key',run_key,'expected',expected,'detail',detail,'verification',verification,
    'revision',revision,'evidence_ref',evidence_ref,'publications',publications
  );
  PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('complete_task',p,event_key)::text,0));
  SELECT * INTO saved FROM memory.task_completion WHERE project=p AND event_id=event_key;
  IF FOUND THEN
    IF saved.request IS DISTINCT FROM request_body THEN
      RAISE SQLSTATE 'PT409' USING MESSAGE = 'Completion event ID was reused with a different payload';
    END IF;
    RETURN saved.response;
  END IF;

  IF expected IS NULL OR coalesce(detail, '') !~ '[^[:space:]]' OR
     coalesce(verification, '') !~ '[^[:space:]]' OR
     coalesce(revision, '') !~ '^([0-9a-f]{40}|[0-9a-f]{64})$' OR
     coalesce(evidence_ref, '') !~ '^refs/heads/[^[:space:]]+$' OR
     jsonb_typeof(publications) IS DISTINCT FROM 'array' THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Completion needs a version, verification, published revision and publications array';
  END IF;
  SELECT * INTO active_run FROM memory.run WHERE project=p AND id=run_key;
  IF NOT FOUND THEN
    RAISE SQLSTATE 'PT404' USING MESSAGE = 'Run not found';
  END IF;
  SELECT * INTO STRICT task_row FROM memory.task
    WHERE project=p AND id=active_run.task_id FOR UPDATE;
  IF task_row.version<>expected OR task_row.status<>'in_progress' OR active_run.ended IS NOT NULL OR
     EXISTS (SELECT 1 FROM memory.event WHERE project=p AND id=event_key) THEN
    RAISE SQLSTATE 'PT409' USING MESSAGE = 'Run, task version or completion event conflicts';
  END IF;
  IF evidence_ref <> ('refs/heads/' || active_run.branch) THEN
    RAISE SQLSTATE 'PT409' USING MESSAGE = 'Published ref must match the active run branch';
  END IF;

  FOR publication IN SELECT value FROM jsonb_array_elements(publications) LOOP
    IF jsonb_typeof(publication) IS DISTINCT FROM 'object' OR
       NOT publication ?& ARRAY['key','expected','kind','scope','disposition','body','source'] OR
       publication - ARRAY['key','expected','kind','scope','disposition','body','source'] <> '{}' OR
       jsonb_typeof(publication -> 'expected') IS DISTINCT FROM 'number' OR
       coalesce(publication ->> 'expected', '') !~ '^[0-9]+$' THEN
      RAISE SQLSTATE 'PT400' USING MESSAGE = 'Invalid knowledge publication fields';
    END IF;
    IF EXISTS (
      SELECT 1 FROM unnest(ARRAY['key','kind','scope','disposition','body','source']) AS fields(field)
      WHERE jsonb_typeof(publication -> field) IS DISTINCT FROM 'string' OR
            coalesce(publication ->> field, '') !~ '[^[:space:]]'
    ) THEN
      RAISE SQLSTATE 'PT400' USING MESSAGE = 'Knowledge publication fields must be nonempty text';
    END IF;
  END LOOP;
  IF (SELECT count(DISTINCT value->>'key') FROM jsonb_array_elements(publications)) <>
     jsonb_array_length(publications) THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Duplicate knowledge publication ID';
  END IF;
  IF EXISTS (
    SELECT 1 FROM unnest(task_row.required_knowledge) AS required(id) WHERE NOT EXISTS (
      SELECT 1 FROM jsonb_array_elements(publications) AS candidate(value) WHERE candidate.value->>'key'=required.id
    )
  ) THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Missing required knowledge publication';
  END IF;

  -- Take publication locks in the same order across different running tasks.
  FOR publication IN SELECT value FROM jsonb_array_elements(publications) ORDER BY (value->>'key') COLLATE "C" LOOP
    published_version := api.publish(
      p,publication->>'key',(publication->>'expected')::integer,
      publication->>'kind',publication->>'scope',
      CASE WHEN publication->>'scope'='branch' THEN active_run.branch ELSE '' END,
      publication->>'body',publication->>'source',revision,active_run.engineer,publication->>'disposition'
    );
    result_batch := result_batch || jsonb_build_array(
      jsonb_build_object('id',publication->>'key','version',published_version)
    );
  END LOOP;

  completed_version := memory.checkpoint(
    p,run_key,event_key,expected,'done',detail,'',verification,revision,false
  );
  answer := jsonb_build_object(
    'status','done','version',completed_version,'task_id',active_run.task_id,'run_id',run_key,
    'revision',revision,'evidence_ref',evidence_ref,'knowledge',result_batch
  );
  INSERT INTO memory.task_completion(project,event_id,request,response)
  VALUES (p,event_key,request_body,answer);
  RETURN answer;
END $$;

-- The HTTP role has no direct privileges on private tables. Only the API
-- wrappers run as the dedicated non-login owner. The two private helpers
-- inherit that owner only when called by an API wrapper.
DO $$
DECLARE
  fn record;
BEGIN
  FOR fn IN
    SELECT p.oid::regprocedure AS signature, n.nspname AS namespace
    FROM pg_proc AS p JOIN pg_namespace AS n ON n.oid=p.pronamespace
    WHERE n.nspname IN ('api','memory')
  LOOP
    EXECUTE format('ALTER FUNCTION %s OWNER TO pilot_gateway',fn.signature);
    EXECUTE format('ALTER FUNCTION %s SET search_path = pg_catalog, memory, pg_temp',fn.signature);
    IF fn.namespace='api' THEN
      EXECUTE format('ALTER FUNCTION %s SECURITY DEFINER',fn.signature);
    END IF;
  END LOOP;
END $$;
REVOKE CREATE ON SCHEMA api,memory FROM pilot_gateway;
REVOKE ALL ON SCHEMA memory FROM pilot_client;
REVOKE ALL ON ALL TABLES IN SCHEMA memory FROM pilot_client;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA api,memory FROM PUBLIC,pilot_client;
GRANT SELECT ON api.approval_history TO pilot_client;
GRANT EXECUTE ON FUNCTION
  api.add_milestone(text,text,text,text),
  api.add_task(text,text,text,text,text,text[]),
  api.claim(text,text,uuid,integer,text,text,text),
  api.checkpoint(text,uuid,uuid,integer,text,text,text,text,text,boolean),
  api.publish(text,text,integer,text,text,text,text,text,text,text,text,text,text),
  api.approve_adr(text,text,integer,text,text,text),
  api.complete_task(text,uuid,uuid,integer,text,text,text,text,jsonb),
  api.recall(text,text,boolean),
  api.context(text,text)
TO pilot_client;

NOTIFY pgrst, 'reload schema';
COMMIT;
