from retry import RetryableError, run

calls = []

def fail():
    calls.append(1)
    raise RetryableError()

try:
    run(fail)
except RetryableError:
    assert len(calls) == 3
else:
    raise AssertionError("retry exhaustion did not raise")
