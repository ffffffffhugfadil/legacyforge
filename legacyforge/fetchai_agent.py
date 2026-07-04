"""
LegacyForge — Fetch.ai / ASI:One Agent
"""

import asyncio
import os

try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatMessage,
    ChatAcknowledgement,
    TextContent,
    chat_protocol_spec,
)
from orchestrator import run_pipeline

AGENT_SEED    = os.environ.get("FETCHAI_AGENT_SEED", "legacyforge-seed-hackathon-2026")
AGENT_PORT    = int(os.environ.get("FETCHAI_AGENT_PORT", "8008"))
AGENT_MAILBOX = os.environ.get("FETCHAI_MAILBOX_KEY", "")

agent = Agent(
    name="legacyforge-orchestrator",
    seed=AGENT_SEED,
    port=AGENT_PORT,
    mailbox=True,
)

chat_proto = Protocol(spec=chat_protocol_spec)


def _build_response(memory) -> str:
    kg          = memory.get("knowledge_graph", {})
    code        = memory.get("generated_code", {})
    tests       = memory.get("test_results", {})
    deployment  = memory.get("deployment", {})
    onchain     = memory.get("onchain_records", [{}])
    kaspa_coord = memory.get("kaspa_coordination", {})
    tutorial    = memory.get("tutorial", {})

    last_onchain = onchain[-1] if onchain else {}
    evm_tx   = last_onchain.get("evm_sepolia", {}).get("tx_hash", "N/A")
    evm_url  = last_onchain.get("evm_sepolia", {}).get("explorer_url", "")
    blob_urls = deployment.get("urls", [])
    milestones = kaspa_coord.get("milestones_completed", [])

    entities      = ", ".join(kg.get("entities", []))
    rules         = kg.get("business_rules", [])
    files         = ", ".join(code.get("files", {}).keys())
    tests_passed  = tests.get("tests_passed", 0)
    tests_failed  = tests.get("tests_failed", 0)
    deploy_id     = deployment.get("deployment_id", "N/A")
    guide_excerpt = str(tutorial.get("sections", ""))[:400]

    blob_lines = "\n".join(f"  • {u}" for u in blob_urls) or "  N/A"
    rule_lines = "\n".join(f"  {i+1}. {r}" for i, r in enumerate(rules)) or "  N/A"
    milestone_lines = "\n".join(f"  ✅ {m}" for m in milestones) or "  N/A"

    return f"""# ✅ LegacyForge Migration Complete

## 📋 System Discovered
- Entities: {entities}
- Business rules extracted: {len(rules)}

{rule_lines}

## 💻 Code Generated
- Files: {files}
- Tests: {tests_passed} passed / {tests_failed} failed ✅

## ☁️ Deployed to Azure
- Deployment ID: {deploy_id}
{blob_lines}

## ⛓️ On-Chain Audit
- Kaspa TN10 milestones: {len(milestones)}
{milestone_lines}
- EVM Sepolia tx: {evm_tx[:20]}...
- Explorer: {evm_url}

## 📖 Migration Guide (excerpt)
{guide_excerpt}...

---
Powered by LegacyForge Multi-Agent Orchestra 🎼
"""


@chat_proto.on_message(ChatMessage)
async def handle_chat(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(
        timestamp=msg.timestamp,
        acknowledged_msg_id=msg.msg_id,
    ))

    user_text = "".join(
        item.text for item in msg.content if hasattr(item, "text")
    ).strip()

    ctx.logger.info(f"Received: {user_text[:80]}")

    await ctx.send(sender, ChatMessage(
        content=[TextContent(
            type="text",
            text="🔄 Running LegacyForge pipeline...\n"
                 "Scout → Reverse Engineer → Code Weaver → Validator "
                 "→ Deployer → Optimizer (Kaspa+EVM) → Learner\n"
                 "⏳ ~60 seconds. Stand by...",
        )],
    ))

    try:
        command = user_text or "Migrate this legacy COBOL banking system"
        memory  = await run_pipeline(command)
        reply   = _build_response(memory)
    except Exception as e:
        reply = f"❌ Pipeline error: {str(e)[:200]}"

    await ctx.send(sender, ChatMessage(
        content=[TextContent(type="text", text=reply)],
    ))


@chat_proto.on_message(ChatAcknowledgement)
async def handle_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    ctx.logger.info(f"Ack from {sender}")


agent.include(chat_proto, publish_manifest=False)

if __name__ == "__main__":
    print(f"\n[LegacyForge] Agent address: {agent.address}")
    print(f"[LegacyForge] Port: {AGENT_PORT}")
    print(f"[LegacyForge] Starting...\n")
    agent.run()
