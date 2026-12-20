FROM sha256:017310dbdf5792f1c14df26ef078605e6104510418fdae810ebd4001700c3d89
COPY energy_counter.py energy_site_aggregation.py energy_site_contract.py energy_site_storage.py mqtt_ingest_multi.py requirements.lock /app/
COPY pip-26.2.2-py3-none-any.whl /tmp/pip-26.2.2-py3-none-any.whl
RUN python -m pip install --no-index --no-deps --force-reinstall --root-user-action=ignore /tmp/pip-26.2.2-py3-none-any.whl
RUN python -c "from pathlib import Path; Path('/tmp/pip-26.2.2-py3-none-any.whl').unlink()"
