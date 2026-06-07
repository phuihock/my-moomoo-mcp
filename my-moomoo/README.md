## Install the agent skill

The companion agent skill lives in this folder. To make it available
for local agent use, symlink or copy this folder into your agent skills directory:

```bash
mkdir -p ~/.agents/skills
ln -s "$PWD/my-moomoo" ~/.agents/skills/my-moomoo
```

Restart your agent client if the skill does not appear automatically. You can then
invoke it explicitly as `/my-moomoo`, or let the agent choose it when a task
mentions Moomoo market data, options data, account/order reads, or trading checks.