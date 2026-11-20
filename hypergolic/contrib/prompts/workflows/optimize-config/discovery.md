Discover the user's project, pain points, and current harness config to produce the `discovery` artifact that all audit states build on

## Inspect
- Read `/harness/main.py` and the prompt files it references (user prompts in `/harness/prompts/`, project prompt at `Project.prompt_path`)
- Built-in role and skill prompts live under `/hypergolic/contrib/prompts/` (read-only) for baseline comparison
- Check `history` when useful to spot repeated friction or tool failures

## Discuss with the user
- Lead with what's painful today: where the agent stalls, asks redundant approvals, or misses context
- Cover how they use the agent on this project, what they repeat manually, and how autonomous they want it to be
- Suggest concrete possibilities based on what's in `/harness/main.py` instead of running a rigid questionnaire
