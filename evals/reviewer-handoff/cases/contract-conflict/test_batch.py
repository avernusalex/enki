from batch import processed_count


assert processed_count(()) is None
assert processed_count(("first", "second")) == 2
