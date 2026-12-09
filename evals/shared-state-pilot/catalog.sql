BEGIN;

CREATE TABLE memory.project_profile_item (
  project text NOT NULL,
  kind text NOT NULL CHECK (kind IN ('reference','integration','dependency')),
  key text NOT NULL,
  version integer NOT NULL CHECK (version > 0),
  data jsonb NOT NULL,
  PRIMARY KEY (project,kind,key,version)
);

CREATE VIEW memory.current_project_profile_item AS
SELECT DISTINCT ON (project,kind,key) project,kind,key,version,data
FROM memory.project_profile_item
ORDER BY project,kind,key,version DESC;

CREATE VIEW memory.profile_project AS
SELECT ids.project AS id, coalesce(card.data->>'name',ids.project) AS name,
       card.version AS reference_version
FROM (
  SELECT project FROM memory.milestone
  UNION SELECT project FROM memory.task
  UNION SELECT project FROM memory.repository_document
  UNION SELECT project FROM memory.knowledge
  UNION SELECT project FROM memory.project_profile_item
) AS ids
LEFT JOIN memory.current_project_profile_item AS card
  ON card.project=ids.project AND card.kind='reference' AND card.key='card';

GRANT SELECT, INSERT ON memory.project_profile_item TO pilot_gateway;
GRANT SELECT ON memory.current_project_profile_item,memory.profile_project TO pilot_gateway;

CREATE FUNCTION api.profile_apply(
  p text, operation uuid, action text, key text, expected integer, data jsonb
)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, memory, pg_temp AS $$
DECLARE
  previous memory.repository_operation;
  request_body jsonb;
  result jsonb;
  old_version integer;
  required_fields text[] := ARRAY['source','revision'];
  optional_fields text[] := ARRAY[]::text[];
BEGIN
  IF coalesce(p,'') !~ '[^[:space:]]' OR operation IS NULL
     OR coalesce(key,'') !~ '[^[:space:]]' OR expected IS NULL OR expected < 0
     OR jsonb_typeof(data) IS DISTINCT FROM 'object' THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Profile write needs project, operation, key, version and object data';
  END IF;
  request_body := jsonb_build_object('domain','profile','action',action,'key',key,'expected',expected,'data',data);
  PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('repository-operation',p,operation)::text,0));
  SELECT * INTO previous FROM memory.repository_operation AS o
  WHERE o.project=p AND o.operation=profile_apply.operation;
  IF FOUND THEN
    IF previous.request IS DISTINCT FROM request_body THEN
      RAISE SQLSTATE 'PT409' USING MESSAGE = 'Repository operation ID was reused with a different payload';
    END IF;
    RETURN previous.receipt;
  END IF;

  IF action='reference' AND key='card' THEN
    required_fields := required_fields || ARRAY['name','body'];
    optional_fields := ARRAY['release'];
  ELSIF action='integration' THEN
    required_fields := required_fields || ARRAY['body'];
  ELSIF action='dependency' AND key=lower(btrim(key)) THEN
    required_fields := required_fields || ARRAY['project','release'];
  ELSE
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Invalid profile action or key';
  END IF;
  IF NOT data ?& required_fields OR data - (required_fields || optional_fields) <> '{}'
     OR EXISTS (
       SELECT 1 FROM jsonb_each(data) AS field(key,value)
       WHERE jsonb_typeof(field.value) <> 'string' OR (field.value #>> '{}') !~ '[^[:space:]]'
     ) OR data->>'revision' !~ '^([0-9a-f]{40}|[0-9a-f]{64})$' THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Profile data needs nonempty text and a Git revision';
  END IF;
  IF action='dependency' AND NOT EXISTS (
    SELECT 1 FROM memory.profile_project AS pr WHERE pr.id=data->>'project'
  ) THEN
    RAISE SQLSTATE 'PT404' USING MESSAGE = 'Dependency project not found; use its canonical catalog ID';
  END IF;

  PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array('project-profile',p,action,key)::text,0));
  SELECT coalesce(max(i.version),0) INTO old_version FROM memory.project_profile_item AS i
  WHERE i.project=p AND i.kind=action AND i.key=profile_apply.key;
  IF old_version<>expected THEN
    RAISE SQLSTATE 'PT409' USING MESSAGE = 'Project profile version conflict';
  END IF;
  INSERT INTO memory.project_profile_item(project,kind,key,version,data)
  VALUES (p,action,key,expected+1,data);
  result := jsonb_build_object('kind',action,'key',key,'version',expected+1);
  INSERT INTO memory.repository_operation(project,operation,request,receipt)
  VALUES (p,operation,request_body,result);
  RETURN result;
END $$;

CREATE FUNCTION api.project_catalog(query text DEFAULT '', max_items integer DEFAULT 25)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, memory, pg_temp AS $$
DECLARE
  result jsonb;
BEGIN
  IF max_items IS NULL OR max_items NOT BETWEEN 1 AND 100 THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'The result limit must be between 1 and 100';
  END IF;
  WITH candidates AS (
    SELECT pr.* FROM memory.profile_project AS pr
    WHERE strpos(lower(pr.id),lower(coalesce(btrim(query),'')))>0
       OR strpos(lower(pr.name),lower(coalesce(btrim(query),'')))>0
    ORDER BY lower(pr.name),pr.id LIMIT max_items+1
  ), page AS (
    SELECT * FROM candidates ORDER BY lower(name),id LIMIT max_items
  )
  SELECT jsonb_build_object(
    'projects',coalesce((
      SELECT jsonb_agg(jsonb_build_object(
        'id',pr.id,'name',pr.name,'reference_version',pr.reference_version,
        'versions',coalesce((
          SELECT jsonb_agg(i.key ORDER BY i.key) FROM memory.current_project_profile_item AS i
          WHERE i.project=pr.id AND i.kind='integration'
        ),'[]'::jsonb)
      ) ORDER BY lower(pr.name),pr.id)
      FROM page AS pr
    ),'[]'::jsonb),
    'truncated',(SELECT count(*)>max_items FROM candidates)
  ) INTO result;
  RETURN result;
END $$;

CREATE FUNCTION api.project_profile(
  selector text DEFAULT NULL, level text DEFAULT 'auto', release text DEFAULT NULL,
  on_branch text DEFAULT '', max_items integer DEFAULT 8, p text DEFAULT NULL
)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = pg_catalog, memory, pg_temp AS $$
DECLARE
  target memory.profile_project;
  item memory.current_project_profile_item;
  target_id text;
  selected_level text := level;
  selected_release text := release;
  matching_ids text[];
  linked_releases text[];
  result jsonb;
  branch text := coalesce(on_branch,'');
BEGIN
  IF level IS NULL OR level NOT IN ('auto','work','integration','reference')
     OR max_items IS NULL OR max_items NOT BETWEEN 1 AND 100
     OR (release IS NOT NULL AND release !~ '[^[:space:]]')
     OR (release IS NOT NULL AND level IN ('work','reference')) THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE = 'Invalid profile level, release or result limit';
  END IF;

  IF selector IS NULL THEN
    target_id := p;
  ELSE
    IF p IS NOT NULL AND level IN ('auto','integration') THEN
      SELECT * INTO item FROM memory.current_project_profile_item AS i
      WHERE i.project=p AND i.kind='dependency' AND i.key=lower(btrim(selector));
    END IF;
    IF item.project IS NULL OR release IS NOT NULL THEN
      IF selector=p THEN
        target_id := p;
      ELSE
        SELECT pr.id INTO target_id FROM memory.profile_project AS pr WHERE pr.id=selector;
      END IF;
    END IF;
    IF target_id IS NULL AND item.project IS NOT NULL THEN
      target_id := item.data->>'project';
      selected_release := coalesce(selected_release,item.data->>'release');
    END IF;
    IF target_id IS NULL THEN
      SELECT array_agg(pr.id) INTO matching_ids FROM memory.profile_project AS pr
      WHERE lower(pr.name)=lower(btrim(selector));
      IF cardinality(matching_ids)>1 THEN
        RAISE SQLSTATE 'PT409' USING MESSAGE = 'Project name is ambiguous; use its canonical ID';
      END IF;
      target_id := matching_ids[1];
    END IF;
  END IF;

  IF selected_level='auto' AND target_id=p AND selected_release IS NULL THEN
    selected_level := 'work';
  END IF;
  IF selected_level='work' AND (p IS NULL OR target_id IS DISTINCT FROM p) THEN
    RAISE SQLSTATE 'PT404' USING MESSAGE = 'Work profile requires the project bound to this checkout';
  END IF;
  SELECT * INTO target FROM memory.profile_project AS pr WHERE pr.id=target_id;
  IF NOT FOUND THEN
    IF selected_level<>'work' THEN
      RAISE SQLSTATE 'PT404' USING MESSAGE = 'Project not found; supply a catalog ID or unique name';
    END IF;
    target.id := p;
    target.name := p;
  END IF;

  IF selected_level IN ('auto','integration') AND selected_release IS NULL AND p IS NOT NULL THEN
    SELECT array_agg(DISTINCT i.data->>'release') INTO linked_releases
    FROM memory.current_project_profile_item AS i
    WHERE i.project=p AND i.kind='dependency' AND i.data->>'project'=target_id;
    IF cardinality(linked_releases)>1 THEN
      RAISE SQLSTATE 'PT409' USING MESSAGE = 'Multiple releases are pinned for this project; use a dependency alias or exact release';
    END IF;
    selected_release := linked_releases[1];
  END IF;
  IF selected_level='auto' THEN
    selected_level := CASE WHEN selected_release IS NULL THEN 'reference' ELSE 'integration' END;
  END IF;

  result := jsonb_build_object('level',selected_level,'project',jsonb_build_object('id',target.id,'name',target.name));
  IF selected_level='reference' THEN
    SELECT * INTO item FROM memory.current_project_profile_item AS i
    WHERE i.project=target_id AND i.kind='reference' AND i.key='card';
    IF NOT FOUND THEN
      RAISE SQLSTATE 'PT404' USING MESSAGE = 'This project has no published reference profile';
    END IF;
    RETURN result || jsonb_build_object('reference',item.data || jsonb_build_object('version',item.version));
  ELSIF selected_level='integration' THEN
    SELECT * INTO item FROM memory.current_project_profile_item AS i
    WHERE i.project=target_id AND i.kind='integration' AND i.key=selected_release;
    IF NOT FOUND THEN
      RAISE SQLSTATE 'PT404' USING MESSAGE = 'No integration profile for the exact release; use an available version or dependency alias';
    END IF;
    RETURN result || jsonb_build_object('integration',item.data || jsonb_build_object(
      'release',item.key,'version',item.version));
  END IF;

  RETURN result || jsonb_build_object('work',jsonb_build_object(
    'branch',branch,
    'tasks',coalesce((
      SELECT jsonb_agg(to_jsonb(t) ORDER BY t.id) FROM (
        SELECT t.id,t.title,t.status,t.milestone_id,t.version,t.record_branch AS branch
        FROM memory.task AS t WHERE t.project=p AND t.status<>'deleted'
        ORDER BY t.id LIMIT max_items
      ) AS t
    ),'[]'::jsonb),
    'milestones',coalesce((
      SELECT jsonb_agg(to_jsonb(m) ORDER BY m.id) FROM (
        SELECT m.id,m.goal,m.acceptance FROM memory.milestone AS m
        WHERE m.project=p ORDER BY m.id LIMIT max_items
      ) AS m
    ),'[]'::jsonb),
    'knowledge',coalesce((
      SELECT jsonb_agg(to_jsonb(k)-'project' ORDER BY k.id) FROM (
        SELECT * FROM api.recall(p,branch,false) AS k ORDER BY k.id LIMIT max_items
      ) AS k
    ),'[]'::jsonb),
    'state',coalesce((
      SELECT jsonb_agg(to_jsonb(d) ORDER BY d.key) FROM (
        SELECT DISTINCT ON (d.key) d.key,d.version,d.data FROM memory.repository_document AS d
        WHERE d.project=p AND d.kind='state' AND branch<>''
          AND d.key ~ '/[^/]+$' AND regexp_replace(d.key,'/[^/]+$','')=branch
        ORDER BY d.key,d.version DESC LIMIT max_items
      ) AS d
    ),'[]'::jsonb)
  ));
END $$;

ALTER FUNCTION api.profile_apply(text,uuid,text,text,integer,jsonb) OWNER TO pilot_gateway;
ALTER FUNCTION api.project_catalog(text,integer) OWNER TO pilot_gateway;
ALTER FUNCTION api.project_profile(text,text,text,text,integer,text) OWNER TO pilot_gateway;
REVOKE EXECUTE ON FUNCTION api.profile_apply(text,uuid,text,text,integer,jsonb),
  api.project_catalog(text,integer),api.project_profile(text,text,text,text,integer,text)
FROM PUBLIC,pilot_client;
GRANT EXECUTE ON FUNCTION api.profile_apply(text,uuid,text,text,integer,jsonb),
  api.project_catalog(text,integer),api.project_profile(text,text,text,text,integer,text)
TO pilot_client;

NOTIFY pgrst, 'reload schema';
COMMIT;
