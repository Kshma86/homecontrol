import json,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
args=['docker','run','--rm','--network','none','--workdir','/source','--read-only','--memory','512m','--cap-drop','ALL','--security-opt','no-new-privileges','-e','PYTHONDONTWRITEBYTECODE=1','-e','PYTHONPATH=/source:/tests:/joint-tests:/workbench-tests']
for src,dst in [(Path('/tmp/hc-planning-completion-source-20261203/backend'),'/source'),(HERE/'tests','/tests'),(HERE.parent/'joint-planning-20261203/tests','/joint-tests'),(HERE.parent/'joint-planning-20261203/payload/backend/tests','/workbench-tests')]:args+=['--mount',f'type=bind,src={src},dst={dst},readonly']
args+=['--entrypoint','python','sha256:d2cc787b67dcd47c900452582bbd366211a97b3cf88d8b14fa034e78fd44d1f3','-B','-m','unittest','-v','test_planning_completion','test_joint_planning','test_power_observation','test_recommendation_observation','test_energy_workbench']
r=subprocess.run(args,capture_output=True,timeout=120);(HERE/'backend-tests.log').write_bytes(r.stdout+r.stderr);print((r.stdout+r.stderr).decode()[-3000:]);raise SystemExit(r.returncode)
