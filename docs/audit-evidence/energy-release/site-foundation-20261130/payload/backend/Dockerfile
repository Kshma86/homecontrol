FROM sha256:0aa2819277b5ddffd98144c8ace4d66194aec9ea3df49b246bf4f92045db8c86
USER root
COPY api_route_modules.py energy_balance.py energy_counter.py energy_history_service.py energy_power_balance.py energy_power_service.py energy_readiness_service.py energy_site_aggregate_service.py energy_site_aggregation.py energy_site_contract.py energy_site_service.py energy_site_storage.py power_wall_service.py requirements.lock /app/
COPY pip-26.2.2-py3-none-any.whl /tmp/pip-26.2.2-py3-none-any.whl
RUN python -m pip install --no-index --no-deps --force-reinstall --root-user-action=ignore /tmp/pip-26.2.2-py3-none-any.whl
RUN python -c "from pathlib import Path; Path('/tmp/pip-26.2.2-py3-none-any.whl').unlink()"
USER 10001:10001
