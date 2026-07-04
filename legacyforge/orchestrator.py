"""
Orchestrator Agent
-------------------
Runs agents sequentially with Kaspa TN10 as the coordination layer.
Each agent must commit its milestone to Kaspa before the next is released.
"""

from agents import scout, reverse, weaver, validator, deployer, optimizer, learner
from shared_memory import SharedMemory
from kaspa_commitment import KaspaCommitmentLayer

PIPELINE = [
    ("Scout",            scout),
    ("Reverse Engineer", reverse),
    ("Code Weaver",      weaver),
    ("Validator",        validator),
    ("Deployer",         deployer),
    ("Optimizer",        optimizer),
    ("Learner",          learner),
]


async def run_pipeline(command: str) -> SharedMemory:
    memory     = SharedMemory()
    input_data = {"target": command}
    kaspa      = KaspaCommitmentLayer()

    print(f"\n[Orchestrator] Received command: \"{command}\"")
    print(f"[Orchestrator] Coordination layer: Kaspa TN10\n")

    for name, agent_module in PIPELINE:
        print(f"[Orchestrator] -> Releasing {name} (Kaspa gate: OPEN)...")

        result     = await agent_module.run(input_data, memory)
        commitment = kaspa.commit(name, result)
        tx_id      = commitment["kaspa_tx"].get("tx_id", "unknown")[:28]

        print(f"[Kaspa] {name}: {commitment['milestone']} | tx: {tx_id}...")

        if not kaspa.verify(name):
            print(f"[Orchestrator] WARNING: {name} commitment failed — halting!")
            break

        print(f"[{name}] done.")
        print()

    coordination = kaspa.coordination_summary()
    memory.set("kaspa_coordination", coordination)

    print("[Orchestrator] Pipeline complete.")
    print(f"[Kaspa] {coordination['total_commitments']} milestones committed.\n")
    return memory
