def can_publish(record):
    return record["state"] != "published"
