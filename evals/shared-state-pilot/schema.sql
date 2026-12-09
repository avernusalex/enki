BEGIN;
CREATE ROLE pilot_client LOGIN;
CREATE SCHEMA memory;
CREATE SCHEMA api;
SET search_path TO memory, public;

CREATE TABLE milestone (
  project text NOT NULL, id text NOT NULL, goal text NOT NULL CHECK (trim(goal) <> ''),
  acceptance text NOT NULL CHECK (trim(acceptance) <> ''), PRIMARY KEY (project, id)
);
CREATE TABLE task (
  project text NOT NULL, id text NOT NULL, milestone_id text NOT NULL,
  title text NOT NULL CHECK (trim(title) <> ''), acceptance text NOT NULL CHECK (trim(acceptance) <> ''),
  version integer NOT NULL DEFAULT 1,
  status text NOT NULL DEFAULT 'todo' CHECK (status IN ('todo','in_progress','blocked','done')),
  PRIMARY KEY (project,id), FOREIGN KEY (project,milestone_id) REFERENCES milestone
);
CREATE TABLE run (
  project text NOT NULL, id uuid NOT NULL, task_id text NOT NULL, engineer text NOT NULL,
  branch text NOT NULL, base_commit text NOT NULL CHECK (base_commit ~ '^[0-9a-f]{40,64}$'),
  started timestamptz NOT NULL DEFAULT now(), ended timestamptz,
  PRIMARY KEY (project,id), FOREIGN KEY (project,task_id) REFERENCES task
);
CREATE UNIQUE INDEX one_active_run ON run(project,task_id) WHERE ended IS NULL;
CREATE TABLE event (
  project text NOT NULL, id uuid NOT NULL, run_id uuid NOT NULL, version integer NOT NULL,
  state text NOT NULL, detail text NOT NULL CHECK (trim(detail) <> ''),
  next_step text NOT NULL, verification text NOT NULL,
  revision text NOT NULL CHECK (revision ~ '^[0-9a-f]{40,64}$'), dirty boolean NOT NULL,
  recorded timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(project,id),
  FOREIGN KEY(project,run_id) REFERENCES run
);
CREATE TABLE knowledge (
  project text NOT NULL, id text NOT NULL, version integer NOT NULL,
  kind text NOT NULL CHECK(kind IN ('adr','experiment','finding')),
  scope text NOT NULL CHECK(scope IN ('project','branch')), branch text NOT NULL,
  body text NOT NULL CHECK(trim(body) <> ''), source text NOT NULL CHECK(trim(source) <> ''),
  revision text NOT NULL CHECK (revision ~ '^[0-9a-f]{40,64}$'),
  author text NOT NULL, recorded timestamptz NOT NULL DEFAULT now(),
  CHECK ((scope='project' AND branch='') OR (scope='branch' AND branch<>'')),
  disposition text NOT NULL,
  CHECK ((kind='adr' AND disposition IN ('proposed','accepted','superseded','unknown'))
      OR (kind='experiment' AND disposition IN ('rejected','supported','inconclusive','unknown'))
      OR (kind='finding' AND disposition IN ('observed','unknown'))),
  PRIMARY KEY(project,id,version)
);
CREATE VIEW api.milestones AS SELECT * FROM milestone;
CREATE VIEW api.tasks AS SELECT * FROM task;
CREATE VIEW api.runs AS SELECT * FROM run;
CREATE VIEW api.events AS SELECT * FROM event;
CREATE VIEW api.knowledge_history AS SELECT * FROM knowledge;

CREATE FUNCTION api.add_milestone(p text, key text, goal text, acceptance text)
RETURNS void LANGUAGE sql AS $$
  INSERT INTO memory.milestone VALUES (p,key,goal,acceptance)
$$;
CREATE FUNCTION api.add_task(p text, key text, parent text, title text, acceptance text)
RETURNS void LANGUAGE sql AS $$
  INSERT INTO memory.task(project,id,milestone_id,title,acceptance) VALUES (p,key,parent,title,acceptance)
$$;

CREATE FUNCTION api.claim(p text, task_key text, run_key uuid, expected integer, engineer text, branch text, revision text)
RETURNS integer LANGUAGE plpgsql SET search_path=memory,pg_catalog AS $$
DECLARE t task; previous run;
BEGIN
  SELECT * INTO STRICT t FROM task WHERE project=p AND id=task_key FOR UPDATE;
  SELECT * INTO previous FROM run WHERE project=p AND id=run_key;
  IF FOUND AND (previous.task_id,previous.engineer,previous.branch,previous.base_commit)
      IS NOT DISTINCT FROM (task_key,engineer,branch,revision) THEN
    RETURN (SELECT min(version) FROM event WHERE project=p AND run_id=run_key);
  END IF;
  IF t.version<>expected OR t.status NOT IN ('todo','blocked') OR previous.id IS NOT NULL THEN
    RAISE SQLSTATE 'PT409' USING MESSAGE='Task version, run ID or status conflicts';
  END IF;
  INSERT INTO run(project,id,task_id,engineer,branch,base_commit) VALUES(p,run_key,task_key,engineer,branch,revision);
  UPDATE task SET status='in_progress', version=version+1 WHERE project=p AND id=task_key;
  INSERT INTO event VALUES(p,run_key,run_key,t.version+1,'in_progress','claimed','','',revision,false,now());
  RETURN t.version+1;
END $$;

CREATE FUNCTION api.checkpoint(p text, run_key uuid, event_key uuid, expected integer, state text,
  detail text, next_step text, verification text, revision text, dirty boolean)
RETURNS integer LANGUAGE plpgsql SET search_path=memory,pg_catalog AS $$
DECLARE r run; t task; prior event;
BEGIN
  SELECT * INTO STRICT r FROM run WHERE project=p AND id=run_key;
  SELECT * INTO STRICT t FROM task WHERE project=p AND id=r.task_id FOR UPDATE;
  SELECT * INTO prior FROM event WHERE project=p AND id=event_key;
  IF FOUND THEN
    IF (prior.run_id,prior.state,prior.detail,prior.next_step,prior.verification,prior.revision,prior.dirty,prior.version)
      IS DISTINCT FROM (run_key,state,detail,next_step,verification,revision,dirty,expected+1) THEN
      RAISE SQLSTATE 'PT409' USING MESSAGE='Event ID already used with a different payload';
    END IF;
    RETURN prior.version;
  END IF;
  IF t.version<>expected OR t.status<>'in_progress'
     OR EXISTS(SELECT 1 FROM run WHERE project=p AND id=run_key AND ended IS NOT NULL) THEN
    RAISE SQLSTATE 'PT409' USING MESSAGE='Run closed or task version changed';
  END IF;
  IF state NOT IN ('in_progress','blocked','done') OR
     (state='done' AND trim(verification)='') OR (state='blocked' AND trim(next_step)='') THEN
    RAISE SQLSTATE 'PT400' USING MESSAGE='Invalid checkpoint or missing evidence/next step';
  END IF;
  INSERT INTO event VALUES(p,event_key,run_key,expected+1,state,detail,next_step,verification,revision,dirty,now());
  UPDATE task SET status=state, version=expected+1 WHERE project=p AND id=r.task_id;
  IF state<>'in_progress' THEN UPDATE run SET ended=now() WHERE project=p AND id=run_key; END IF;
  RETURN expected+1;
END $$;

CREATE FUNCTION api.publish(p text, key text, expected integer, kind text, scope text, branch text,
  body text, source text, revision text, author text, disposition text)
RETURNS integer LANGUAGE plpgsql SET search_path=memory,pg_catalog AS $$
DECLARE latest knowledge;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtextextended(jsonb_build_array(p,key)::text,0));
  SELECT * INTO latest FROM knowledge WHERE project=p AND id=key ORDER BY version DESC LIMIT 1;
  IF coalesce(latest.version,0)<>expected OR (latest.id IS NOT NULL AND
       (latest.kind,latest.scope,latest.branch) IS DISTINCT FROM (kind,scope,branch)) THEN
    RAISE SQLSTATE 'PT409' USING MESSAGE='Knowledge version or scope conflicts';
  END IF;
  INSERT INTO knowledge VALUES(p,key,expected+1,kind,scope,branch,body,source,revision,author,now(),disposition);
  RETURN expected+1;
END $$;

CREATE FUNCTION api.recall(p text, on_branch text, include_other_branches boolean DEFAULT false)
RETURNS SETOF memory.knowledge LANGUAGE sql STABLE AS $$
  SELECT current.* FROM (
    SELECT DISTINCT ON (id) k.* FROM memory.knowledge k
    WHERE project=p AND (scope='project' OR branch=on_branch OR include_other_branches)
    ORDER BY id, version DESC
  ) current WHERE kind<>'adr' OR disposition='accepted'
  ORDER BY id
$$;

CREATE FUNCTION api.context(p text, task_key text)
RETURNS jsonb LANGUAGE sql STABLE AS $$
  SELECT jsonb_build_object('task',to_jsonb(t),'milestone',to_jsonb(m),
    'run',to_jsonb(r),'checkpoint',to_jsonb(e)) FROM memory.task t
  JOIN memory.milestone m ON (t.project,t.milestone_id)=(m.project,m.id)
  LEFT JOIN LATERAL (SELECT * FROM memory.run WHERE project=p AND task_id=t.id ORDER BY started DESC LIMIT 1) r ON true
  LEFT JOIN LATERAL (SELECT * FROM memory.event WHERE project=p AND run_id=r.id ORDER BY version DESC LIMIT 1) e ON true
  WHERE t.project=p AND t.id=task_key
$$;

GRANT USAGE ON SCHEMA api,memory TO pilot_client;
GRANT SELECT,INSERT,UPDATE ON ALL TABLES IN SCHEMA memory TO pilot_client;
GRANT SELECT ON ALL TABLES IN SCHEMA api TO pilot_client;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA api TO pilot_client;
COMMIT;
