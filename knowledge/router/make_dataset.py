import csv
from pathlib import Path
import random

OUT_PATH = Path(__file__).resolve().parent / "tasks_synthetic.csv"


def generate_synthetic_dataset(out_path: Path = OUT_PATH, total_rows: int = 300) -> None:
    random.seed(42)

    easy_templates = [
        ("Update copy text for {feature} button in {ui}", "developer", (1, 2), 0),
        ("Tweak {style_attr} styling on {ui} component", "developer", (1, 2), 0),
        ("Rename {feature} prop in {ui} interface", "developer", (1, 2), 0),
        ("Add an optional field {field} to {model} entity", "developer", (1, 3), 0),
        ("Write basic unit test for {feature} helper", "qa", (1, 2), 0),
        ("Fix typo in error message for {feature}", "developer", (1, 1), 0),
        ("Document requirements for {feature} ticket", "pm", (1, 1), 0),
        ("Update deployment manifest replica count", "devops", (1, 2), 0),
    ]

    hard_templates = [
        ("Design new multi-region event-driven architecture for {service}", "architect", (5, 12), 1),
        ("Implement OAuth2 authentication and token rotation in {service}", "security", (4, 9), 1),
        ("Process credit card charges with idempotency and retry queue", "developer", (3, 8), 1),
        ("Execute zero-downtime PostgreSQL schema migration on {table}", "devops", (3, 7), 0),
        ("Remediate critical SQL injection and SSRF vulnerability in {service}", "security", (4, 10), 0),
        ("Resolve distributed deadlock and concurrency race in {service}", "developer", (4, 8), 0),
        ("Coordinate multi-service transaction rollback across payment gateways", "architect", (6, 14), 1),
        ("Implement comprehensive fuzzing and pen-test suite for {service}", "qa", (5, 11), 1),
    ]

    slots = {
        "feature": ["checkout", "login", "profile", "export", "billing", "search", "upload"],
        "ui": ["PrimaryButton", "Modal", "TextInput", "Card", "Toast", "Navbar"],
        "style_attr": ["padding", "margin", "font-size", "color", "border-radius"],
        "field": ["created_by", "nickname", "notes", "display_order", "is_archived"],
        "model": ["User", "Payment", "Order", "Session", "Invoice"],
        "service": ["auth-service", "payments-engine", "api-gateway", "ledger-core"],
        "table": ["payments", "users", "transactions", "audit_logs"],
    }

    ambiguous_modifiers = [
        "Investigate and handle ",
        "Review and update behavior for ",
        "Analyze requirements and patch ",
    ]

    rows = []
    # Balance target: ~55% easy, 45% hard
    num_easy = int(total_rows * 0.55)
    num_hard = total_rows - num_easy

    def format_text(template: str) -> str:
        text = template
        for k, v in slots.items():
            if f"{{{k}}}" in text:
                text = text.replace(f"{{{k}}}", random.choice(v))
        if random.random() < 0.15:  # 15% ambiguous wording
            text = random.choice(ambiguous_modifiers) + text[0].lower() + text[1:]
        return text

    for _ in range(num_easy):
        tmpl, node, f_range, has_api = random.choice(easy_templates)
        num_f = random.randint(f_range[0], f_range[1])
        label = "easy" if random.random() >= 0.10 else "hard"  # 10% label noise
        rows.append((format_text(tmpl), node, num_f, has_api, label, "synthetic"))

    for _ in range(num_hard):
        tmpl, node, f_range, has_api = random.choice(hard_templates)
        num_f = random.randint(f_range[0], f_range[1])
        label = "hard" if random.random() >= 0.10 else "easy"  # 10% label noise
        rows.append((format_text(tmpl), node, num_f, has_api, label, "synthetic"))

    random.shuffle(rows)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["task_text", "node", "num_files", "has_new_api", "label", "source"])
        writer.writerows(rows)

    print(f"Generated {len(rows)} synthetic rows in {out_path}")


if __name__ == "__main__":
    generate_synthetic_dataset()
