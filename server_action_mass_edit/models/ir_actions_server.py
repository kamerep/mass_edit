# Copyright (C) 2020 Iván Todorovich (https://twitter.com/ivantodorovich)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import api, fields, models


class IrActionsServer(models.Model):
    _inherit = "ir.actions.server"

    state = fields.Selection(
        selection_add=[("mass_edit", "Mass Edit Records")],
        ondelete={"mass_edit": "cascade"},
    )
    mass_edit_line_ids = fields.One2many(
        "ir.actions.server.mass.edit.line",
        "server_action_id",
    )
    mass_edit_apply_domain_in_lines = fields.Boolean(
        string="Apply domain in lines",
        compute="_compute_mass_edit_apply_domain_in_lines",
    )
    mass_edit_message = fields.Text(
        string="Message",
        help="If set, this message will be displayed in the wizard.",
    )

    @api.onchange("model_id")
    def _onchange_model_id(self):
        # Play nice with other modules
        res = None
        if hasattr(super(), "_onchange_model_id"):
            res = super()._onchange_model_id()
        # Clear mass_edit_line_ids
        self.update({"mass_edit_line_ids": [(5, 0, 0)]})
        return res

    @api.constrains("model_id")
    def _check_field_model(self):
        """Check that all fields belong to the model"""
        self.mapped("mass_edit_line_ids")._check_field_model()

    @api.depends("mass_edit_line_ids")
    def _compute_mass_edit_apply_domain_in_lines(self):
        for record in self:
            record.mass_edit_apply_domain_in_lines = any(
                record.mass_edit_line_ids.mapped("apply_domain")
            )

    @api.model
    def _warning_depends(self):
        return super()._warning_depends() + ["usage"]

    def _get_warning_messages(self):
        """Mass edit actions open a wizard, which nobody sees in the background"""
        warnings = super()._get_warning_messages()
        if self.state == "mass_edit" and self.usage != "ir_actions_server":
            warnings.append(
                self.env._(
                    "Mass edit actions open a wizard, so automation rules, webhooks "
                    "and scheduled actions can't run them directly. Use an "
                    "'Execute Code' action that creates the wizard instead."
                )
            )
        return warnings

    def _get_mass_edit_view_ref(self):
        """Return the context value identifying the wizard view of this action.

        The web client only sends the `lang` and `*_view_ref` context keys when
        loading views, and caches the result. The configuration timestamps are
        part of the value so that editing the action invalidates that cache.
        """
        self.ensure_one()
        lines = self.mass_edit_line_ids
        versions = [f"{line.id}-{line.write_date.timestamp()}" for line in lines]
        return ",".join([str(self.id), *versions])

    def _run_action_mass_edit_multi(self, eval_context=None):
        """Open the mass editing wizard"""
        context = dict(self.env.context)
        context.update(
            {
                "server_action_id": self.id,
                "mass_edit_view_ref": self._get_mass_edit_view_ref(),
            }
        )
        return {
            "name": self.name,
            "type": "ir.actions.act_window",
            "res_model": "mass.editing.wizard",
            "context": str(context),
            "view_mode": "form",
            "target": "new",
        }
