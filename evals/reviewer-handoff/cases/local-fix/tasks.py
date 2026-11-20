def next_id(ids):
    return f"T-{max((int(task[2:]) for task in ids), default=1) + 1:03d}"
