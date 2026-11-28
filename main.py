from core.plugin import BasePlugin, logger

PROVIDER_DIR = "provider"
PROVIDER_FORMAT = "QwenTokenPlan"


class QwenTokenPlanPlugin(BasePlugin):
    """Registers the Qwen Token Plan provider component with the host."""

    async def initialize(self):
        provider_format = await self.ctx.register_provider(PROVIDER_DIR)
        logger.info(f"[qwen-token-plan] provider {provider_format} registered")

    async def terminate(self):
        await self.ctx.unregister_provider(PROVIDER_FORMAT)
