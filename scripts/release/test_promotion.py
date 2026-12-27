"""Exercise the workflow's promotion loop without a registry, client or credentials."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest


REPO = Path(__file__).resolve().parents[2]


def promotion(path):
    block = (REPO / path).read_text().split("- name: Promote verified release image\n", 1)[1]
    return textwrap.dedent(block.split("        run: |\n", 1)[1].split("\n      - name:", 1)[0])


STEP = promotion("scripts/release/p03/release.yml")
PUBLIC_STEP = promotion(".github/workflows/release.yml")
EXACT = "registry.invalid/team/owlmail:0.0.0-sim"
ALIAS = "registry.invalid/team/owlmail:current"
DIGEST = "sha256:" + hashlib.sha256(b"SIM-01").hexdigest()

# Only shell built-ins are available. All five utilities model the exact calls
# in the workflow, so an unexpected client invocation fails without networking.
FAKES = r"""
jq() {
  [[ "$*" == "-er .image.index $RUNNER_TEMP/accepted/manifest.json" ]] || return 2
  printf '%s\n' "$PIN"
}
grep() {
  [[ "$1" == -Fxq ]] || return 2
  while IFS= read -r label; do
    if [[ "$label" == "$2" ]]; then return 0; fi
  done
  return 1
}
skopeo() {
  if [[ "$1" == copy ]]; then
    [[ "$*" == "copy --all --preserve-digests oci-archive:$RUNNER_TEMP/accepted/image.tar docker://"* ]] || return 2
    printf 'copy %s\n' "$5" >> "$RUNNER_TEMP/trace"
    [[ "$5" != "$FAIL" ]]
  elif [[ "$1" == inspect && "$2" == --raw ]]; then
    printf 'read %s\n' "$3" >> "$RUNNER_TEMP/trace"
    if [[ "$3" == "$DRIFT" ]]; then printf 'changed\n'; else printf 'SIM-01\n'; fi
  else
    return 2
  fi
}
sha256sum() {
  IFS= read -r body
  if [[ "$body" == SIM-01 ]]; then printf '%s  -\n' "${PIN#sha256:}"; else printf 'wrong  -\n'; fi
}
cut() {
  [[ "$1" == '-d ' && "$2" == -f1 ]] || return 2
  read -r result _
  printf '%s\n' "$result"
}
"""


class Promotion(unittest.TestCase):
    def exercise(self, tags, expected, ok=False, drift="", fail=""):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("trace", "output"):
                (root / name).touch()
            env = dict(PATH=str(root), RUNNER_TEMP=folder, GITHUB_OUTPUT=str(root / "output"),
                       RELEASE_VERSION="0.0.0-sim", REGISTRY="registry.invalid", IMAGE_NAME="team/owlmail",
                       TAGS="\n".join(tags), PIN=DIGEST, DRIFT=drift, FAIL=fail)
            proc = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", FAKES + STEP],
                                  cwd=root, env=env, capture_output=True, text=True, timeout=5)
            self.assertEqual(proc.returncode == 0, ok, proc.stderr)
            self.assertEqual((root / "trace").read_text().splitlines(), expected)
            self.assertEqual((root / "output").read_text(), "digest=" + DIGEST + "\n" if ok else "")

    def test_exact_is_verified_before_aliases(self):
        self.exercise([ALIAS, EXACT], [verb + " docker://" + tag
                                      for tag in (EXACT, ALIAS) for verb in ("copy", "read")], ok=True)

    def test_missing_exact_never_contacts_registry(self):
        self.exercise([ALIAS], [])

    def test_digest_drift_stops_aliases_and_signing(self):
        self.exercise([EXACT, ALIAS], ["copy docker://" + EXACT, "read docker://" + EXACT], drift="docker://" + EXACT)

    def test_failed_copy_stops_before_readback(self):
        self.exercise([EXACT, ALIAS], ["copy docker://" + EXACT], fail="docker://" + EXACT)


# The public workflow also promotes an existing digest. Run the exact Bash
# loop with an empty PATH so neither test can contact a real registry.
PUBLIC_FAKES = r"""
grep() {
  [[ "$1" == -Fxq ]] || return 2
  while IFS= read -r label; do
    if [[ "$label" == "$2" ]]; then return 0; fi
  done
  return 1
}
docker() {
  if [[ "$*" == "buildx imagetools create --tag ${5:-} $REGISTRY/$IMAGE_NAME@$IMAGE_DIGEST" ]]; then
    printf 'tag %s\n' "$5" >> trace
    [[ "$5" != "$FAIL" ]]
  elif [[ "$*" == "buildx imagetools inspect $4" ]]; then
    printf 'read %s\n' "$4" >> trace
    if [[ "$4" == "$DRIFT" ]]; then printf 'Digest: wrong\n'; else printf 'Digest: %s\n' "$IMAGE_DIGEST"; fi
  else
    return 2
  fi
}
awk() {
  read -r label digest
  [[ "$label" == Digest: ]] || return 2
  printf '%s\n' "$digest"
}
"""


class StandalonePromotion(unittest.TestCase):
    def test_probed_digest_is_promoted_and_checked_before_aliases(self):
        first = ["tag " + EXACT, "read " + EXACT]
        for label, tags, fail, drift, expected in [
            ("success", [ALIAS, EXACT], "", "", first + ["tag " + ALIAS, "read " + ALIAS]),
            ("missing exact", [ALIAS], "", "", []),
            ("digest drift", [ALIAS, EXACT], "", EXACT, first),
            ("push failure", [ALIAS, EXACT], EXACT, "", first[:1]),
        ]:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as folder:
                trace = Path(folder) / "trace"
                trace.touch()
                env = dict(PATH=folder, IMAGE_DIGEST=DIGEST, REGISTRY="registry.invalid",
                           IMAGE_NAME="team/owlmail", APP_VERSION="0.0.0-sim",
                           TAGS="\n".join(tags), FAIL=fail, DRIFT=drift)
                proc = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", PUBLIC_FAKES + PUBLIC_STEP],
                                      cwd=folder, env=env, capture_output=True, text=True, timeout=5)
                self.assertEqual(proc.returncode == 0, label == "success", proc.stderr)
                self.assertEqual(trace.read_text().splitlines(), expected)
