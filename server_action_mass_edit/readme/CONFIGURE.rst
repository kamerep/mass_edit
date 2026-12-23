* Go to *Settings / Technical / Actions / Server Actions* and configure the object and fields for Mass Editing.

* Select the object and add the fields of that object on which you want to apply mass editing.

.. image:: ../static/description/mass_editing_form.png
   :width: 70%

* *Add Action*: Click on *Create Contextual Action* to add mass editing in *Action* menu.


**Options**

* You can add an extra message that will be displayed in the wizard.

* This module plays nicely with `server_action_domain`, allowing you to limit
  the mass editing action with a domain.

**Webhooks and automation rules**

A *Mass Edit Records* action opens a wizard, so automation rules, webhooks and
scheduled actions refuse it. To mass edit from a webhook (*Automation Rules* app),
create an automation rule triggered *On webhook* with:

* *Target Record*: ``model.browse(payload['ids'])``
* an *Execute Code* action, where ``42`` is the ID of the mass edit action::

    env["mass.editing.wizard"].with_context(
        server_action_id=42, active_ids=record.ids
    ).create(payload["values"])

The payload holds, for each field, the operation and the value::

    {
      "ids": [7, 8],
      "values": {"selection__email": "set", "email": "new@example.com"}
    }

The operations are ``ignore``, ``set`` and ``remove``, plus ``add`` and
``remove_m2m`` for many2many fields. One2many fields use ``set_o2m`` and
``add_o2m``. Only the fields configured on the mass edit action are accepted.

The webhook URL is its only credential and the rule runs with full access rights:
keep the URL secret, and configure only the fields the caller may change.
