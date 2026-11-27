-- 1.0: the People list's "Recently changed" and "Newest" orders, without sorting every row.
CREATE INDEX people_by_updated ON people (updated_at, id) WHERE deleted_at IS NULL;
CREATE INDEX people_by_created ON people (created_at, id) WHERE deleted_at IS NULL;
CREATE INDEX organisations_by_updated ON organisations (updated_at, id) WHERE deleted_at IS NULL;
