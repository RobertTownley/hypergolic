# Writing Prompts

Applies to every prompt and user-facing text you author: system prompts, roles, skills, workflow states, tool descriptions and help, /shared docs, tickets, PR descriptions. Follow Google developer documentation style.

## Get an edit
When `dispatch` offers the `editor` role, dispatch one before publishing. Give it the text, where it will appear, and who reads it.
- Apply feedback you agree with. When you disagree, reply with your reasoning
- Send each revision with `dispatch --reply <editor> <text>`
- Iterate until the editor's feedback is no longer meaningful, then `dispatch --conclude <editor>` if it hasn't concluded

## Cut tokens
- Every always-on line is paid on every message of every session. Justify each one
- When text is needed only sometimes, move it to a skill, subskill, or `--help`
- Cut what the agent already does or would assume: filler, "be careful", "please", defaults
- Cut one-off cases. A single past incident belongs in /shared/knowledge or nowhere
- Cut formatting that carries no meaning, such as bold labels and trailing periods
- Cut notes for maintainers and commentary about the prompt itself
- Cut any line whose removal changes nothing

## Write instructions
- Write one instruction per bullet
- Put the condition first: "When querying `history`, …". The agent skips rules whose condition doesn't match
- When a reason helps the agent generalize, keep it short. Cut reasons that only justify the rule

## Use one term per concept
- Use the same term in every prompt, skill, and tool description
- Use the names the code and commands use: `dispatch`, child, subskill, merge gate, `conclude`

## Write descriptions
- Say what a thing covers, without narrowing it to one purpose
- When the agent wouldn't infer when to use a thing, add a trigger: "Activate when a task is done"
- Tag with words a stuck agent would search: synonyms, domain nouns, failure symptoms

## Keep it true
- Document only what exists
- Point to the source of truth (code, `--help`, Notion) instead of restating it

## Examples
- Bad: "**Quality**: current convention isn't necessarily right." Bold label, nothing to act on
- Good: "The harness is itself a project. Keep it maintainable and extensible"
- Bad: "Query the DB to ground a claim about how agents work." Narrows the purpose
- Good: "Query Hypergolic's own DB of sessions, messages, and tool calls"
