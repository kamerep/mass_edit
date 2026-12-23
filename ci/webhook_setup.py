"""Create the records used by the Bruno collection. Use a test database only.

    RECEIVER_URL=http://127.0.0.1:8187/odoo VARS_FILE=vars.json \\
        odoo-bin shell -d <database> < ci/webhook_setup.py

The variables needed by Bruno are written to VARS_FILE, or printed.
"""

import json
import os

from odoo.exceptions import ValidationError

receiver_url = os.environ.get("RECEIVER_URL", "http://127.0.0.1:8187/odoo")
model = env.ref("base.model_res_partner")  # noqa: F821


def field(name):
    return env.ref(f"base.field_res_partner__{name}").id  # noqa: F821


def lines(*names):
    return [(0, 0, {"field_id": field(name)}) for name in names]


def rule(name, trigger, action, **values):
    return env["base.automation"].create(  # noqa: F821
        {
            "name": name,
            "model_id": model.id,
            "trigger": trigger,
            "action_server_ids": [
                (0, 0, {"model_id": model.id, "usage": "base_automation", **action})
            ],
            **values,
        }
    )


env["base.automation"].search([("name", "=like", "Bruno: %")]).unlink()  # noqa: F821
mass_edit = env["ir.actions.server"].create(  # noqa: F821
    {
        "name": "Bruno: mass edit contacts",
        "model_id": model.id,
        "state": "mass_edit",
        "mass_edit_line_ids": lines("email", "phone", "category_id"),
    }
)
# Incoming webhook: the payload holds the ids and the values of the wizard
code = f"""env["mass.editing.wizard"].with_context(
    server_action_id={mass_edit.id}, active_ids=record.ids
).create(payload["values"])"""
inbound = rule(
    "Bruno: mass edit from webhook",
    "on_webhook",
    {"name": "Bruno: apply mass edit", "state": "code", "code": code},
    record_getter="model.browse(payload['ids'])",
    log_webhook_calls=True,
)
# A mass edit action attached to a webhook opens a wizard nobody sees
try:
    with env.cr.savepoint():  # noqa: F821
        rule(
            "Bruno: wizard from webhook",
            "on_webhook",
            {
                "name": "Bruno: open wizard",
                "state": "mass_edit",
                "mass_edit_line_ids": lines("email"),
            },
        )
except ValidationError:
    pass
else:
    raise AssertionError("A webhook must not accept a mass edit action")
# Outgoing webhook: sent for each contact whose email changes
rule(
    "Bruno: email changed",
    "on_create_or_write",
    {
        "name": "Bruno: notify receiver",
        "state": "webhook",
        "webhook_url": receiver_url,
        "webhook_field_ids": [(6, 0, [field("name"), field("email")])],
    },
    trigger_field_ids=[(6, 0, [field("email")])],
)
partners = env["res.partner"].create(  # noqa: F821
    [{"name": f"Bruno contact {i}", "phone": "+1 555 0100"} for i in (1, 2)]
)
tag = env["res.partner.category"].create({"name": "Bruno tag"})  # noqa: F821
env.cr.commit()  # noqa: F821

values = {
    "hook_id": inbound.webhook_uuid,
    "partner_1": partners[0].id,
    "partner_2": partners[1].id,
    "tag_id": tag.id,
}
if os.environ.get("VARS_FILE"):
    with open(os.environ["VARS_FILE"], "w") as vars_file:
        json.dump(values, vars_file, indent=2)
else:
    print(json.dumps(values, indent=2))
