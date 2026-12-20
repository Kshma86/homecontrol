import json,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
args=['docker','run','--rm','--network','none','--workdir','/app','--read-only','--memory','512m','--cap-drop','ALL','--security-opt','no-new-privileges','-e','PYTHONDONTWRITEBYTECODE=1','-e','PYTHONPATH=/app:/tests:/joint-tests:/workbench-tests']
for src,dst in [(HERE/'tests','/tests'),(HERE.parent/'joint-planning-20261203/tests','/joint-tests'),(HERE.parent/'joint-planning-20261203/payload/backend/tests','/workbench-tests')]:args+=['--mount',f'type=bind,src={src},dst={dst},readonly']
args+=['--entrypoint','python','sha256:87d77f3b8464bc50f0345b534910744335e6e7dd1efe9301ca0dfeae485887d8','-B','-m','unittest','-v','test_planning_completion','test_joint_planning','test_power_observation','test_recommendation_observation','test_energy_workbench']
r=subprocess.run(args,capture_output=True,timeout=120);(HERE/'backend-image-tests.log').write_bytes(r.stdout+r.stderr);print((r.stdout+r.stderr).decode()[-3000:]);raise SystemExit(r.returncode)
