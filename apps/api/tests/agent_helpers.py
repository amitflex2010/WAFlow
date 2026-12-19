import json
import uuid

from app.core.context import tenant_session
from app.models.tables import Agent, AgentPromptVersion


def make_agent(tenant_id, prompt="Be kind.", status="active", **policy):
    with tenant_session(tenant_id, "system") as context:
        agent = Agent(id=uuid.uuid4(), tenant_id=context.tenant_id, name="Assistant", status=status)
        context.db.add(agent)
        context.db.flush()
        version = AgentPromptVersion(
            id=uuid.uuid4(),
            tenant_id=context.tenant_id,
            agent_id=agent.id,
            version=1,
            system_prompt=prompt,
            policy_config=json.loads(json.dumps(policy)),
        )
        context.db.add(version)
        context.db.flush()
        agent.active_version_id = version.id
        context.db.commit()
        return agent.id
