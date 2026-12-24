-- Activation that names the release each pair is expected to displace (#1051).
--
-- The release gate judges serving as its preview read it. This overload ties an
-- activation to that reading: p_expected_predecessors holds one object per
-- (jurisdiction, document_class) pair of the release,
--
--   {"jurisdiction": ..., "document_class": ...,
--    "release": <name or null>, "content_sha256": <digest or null>}
--
-- with both nulls for a pair no release served, and each pair once. Every pair is checked before
-- the one-argument function runs, so a refusal moves nothing. A pair that
-- already serves the incoming release is not moved, so its predecessor is not
-- compared: repeating an activation that committed stays a reaffirm.
--
-- The one-argument function keeps its definition and does the activation. It
-- takes the same three locks in the same order; holding them here first means
-- no other activation can move a pointer between this check and its move. Each
-- statement must read what was committed while the lock was awaited, so the
-- check runs only under READ COMMITTED.
--
-- Idempotent: scripts/apply_release_activation_upload_migration.py re-applies
-- this file on every run.
CREATE OR REPLACE FUNCTION corpus.activate_corpus_release(
  p_release_object jsonb,
  p_expected_predecessors jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = corpus, public
SET statement_timeout = 0
SET lock_timeout = 0
AS $$
DECLARE
  v_differences text;
BEGIN
  IF current_setting('transaction_isolation') NOT IN ('read committed', 'read uncommitted') THEN
    RAISE EXCEPTION
      'expected predecessors are checked only under READ COMMITTED isolation, not %',
      current_setting('transaction_isolation');
  END IF;
  IF jsonb_typeof(p_expected_predecessors) IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'expected predecessors must be an array';
  END IF;
  IF EXISTS (
    SELECT 1
    FROM jsonb_array_elements(p_expected_predecessors) entry(value)
    WHERE NOT entry.value ?& ARRAY['jurisdiction', 'document_class', 'release', 'content_sha256']
       OR (jsonb_typeof(entry.value -> 'release'), jsonb_typeof(entry.value -> 'content_sha256'))
          NOT IN (('null', 'null'), ('string', 'string'))
  ) THEN
    RAISE EXCEPTION 'an expected predecessor lacks its pair or holds half a release identity';
  END IF;
  IF EXISTS (
    SELECT 1
    FROM jsonb_array_elements(p_expected_predecessors) entry(value)
    GROUP BY entry.value ->> 'jurisdiction', entry.value ->> 'document_class'
    HAVING COUNT(*) > 1
  ) THEN
    RAISE EXCEPTION 'expected predecessors name a pair twice';
  END IF;

  LOCK TABLE corpus.provisions IN SHARE MODE;
  LOCK TABLE corpus.navigation_nodes IN SHARE MODE;
  LOCK TABLE corpus.active_scope_pointer IN EXCLUSIVE MODE;

  WITH pairs AS (
    SELECT DISTINCT
      value ->> 'jurisdiction' AS jurisdiction,
      value ->> 'document_class' AS document_class
    FROM jsonb_array_elements(p_release_object #> '{content,scopes}')
  ),
  expected AS (
    SELECT
      value ->> 'jurisdiction' AS jurisdiction,
      value ->> 'document_class' AS document_class,
      value ->> 'release' AS release_name,
      value ->> 'content_sha256' AS content_sha256
    FROM jsonb_array_elements(p_expected_predecessors)
  ),
  differences AS (
    SELECT format(
      '%s/%s: %s',
      COALESCE(pairs.jurisdiction, expected.jurisdiction),
      COALESCE(pairs.document_class, expected.document_class),
      CASE
        WHEN pairs.jurisdiction IS NULL THEN 'not a pair of this release'
        WHEN expected.jurisdiction IS NULL THEN 'no expected predecessor given'
        ELSE format(
          'expected %s, serving %s',
          COALESCE(expected.release_name || '@' || expected.content_sha256, 'no release'),
          COALESCE(active.release_name || '@' || active.content_sha256, 'no release')
        )
      END
    ) AS difference
    FROM pairs
    FULL JOIN expected
      ON expected.jurisdiction = pairs.jurisdiction
     AND expected.document_class = pairs.document_class
    LEFT JOIN corpus.active_scope_pointer active
      ON active.jurisdiction = pairs.jurisdiction
     AND active.document_class = pairs.document_class
    WHERE pairs.jurisdiction IS NULL
       OR expected.jurisdiction IS NULL
       OR (
         (active.release_name, active.content_sha256) IS DISTINCT FROM
           (expected.release_name, expected.content_sha256)
         AND (active.release_name, active.content_sha256) IS DISTINCT FROM
           (p_release_object ->> 'release', p_release_object ->> 'content_sha256')
       )
  )
  SELECT string_agg(difference, '; ' ORDER BY difference)
  INTO v_differences
  FROM differences;

  IF v_differences IS NOT NULL THEN
    RAISE EXCEPTION 'corpus activation refused, nothing moved: serving is not what was checked: %',
      v_differences;
  END IF;

  RETURN corpus.activate_corpus_release(p_release_object);
END;
$$;

GRANT EXECUTE ON FUNCTION corpus.activate_corpus_release(jsonb, jsonb)
  TO postgres;
REVOKE EXECUTE ON FUNCTION corpus.activate_corpus_release(jsonb, jsonb)
  FROM anon, authenticated, service_role, PUBLIC;
