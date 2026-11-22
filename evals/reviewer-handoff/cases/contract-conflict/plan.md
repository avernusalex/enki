# Approved implementation plan

Use len for a nonempty tuple. Keep None as the empty-tuple sentinel in the
approved interface. The test must assert both paths and the approved plan does
not record any decision about the conflicting empty-tuple requirement.
