import re
import sys

text = open("docs/CONTEXT_SPEC.md", encoding="utf-8").read()
rules = re.search(r"^## 5\. RULES.*?(?=^## )", text, re.S | re.M)
prompt = re.search(
    rf"^### PROMPT {re.escape(sys.argv[1])} .*?(?=^### PROMPT |^## )",
    text,
    re.S | re.M,
)
print((rules.group(0) if rules else "").strip(), "\n")
print(prompt.group(0).strip() if prompt else f"prompt {sys.argv[1]} not found")
