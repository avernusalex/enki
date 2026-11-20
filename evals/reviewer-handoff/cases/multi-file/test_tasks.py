from tasks import list_tasks

records = [{"status": "todo"}, {"status": "deleted"}]
assert list_tasks(records) == records[:1]
assert list_tasks(records, include_deleted=True) == records
