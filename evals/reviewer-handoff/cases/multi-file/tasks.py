def list_tasks(records, include_deleted=False):
    return [r for r in records if include_deleted or r["status"] != "deleted"]
