# Copyright (C) 2016 Serpent Consulting Services Pvt. Ltd. (support@serpentcs.com)
# Copyright (C) 2020 Iván Todorovich (https://twitter.com/ivantodorovich)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from copy import deepcopy

from lxml import etree
from psycopg2 import IntegrityError

from odoo import Command, api, fields, models
from odoo.exceptions import UserError


class MassEditingWizard(models.TransientModel):
    _name = "mass.editing.wizard"
    _description = "Wizard for mass edition"

    operation_description_info = fields.Text(readonly=True)
    operation_description_warning = fields.Text(readonly=True)
    operation_description_danger = fields.Text(readonly=True)
    message = fields.Text(readonly=True)
    write_record_by_record = fields.Boolean(
        help="This option will write the records one by one, instead of all at once.\n"
        "This is useful when you are editing a lot of records and one of the "
        "records raises an error. \n  With this option, the error message will be "
        "more specific to facillitate the undertanding of the error."
    )

    @api.model
    def _get_mass_edit_action(self):
        """Return the (sudoed) server action being run, if any.

        When loading views, the web client drops every context key but `lang` and
        the `*_view_ref` ones, so the action is also found through such a key.
        """
        action_id = self.env.context.get("server_action_id")
        if not action_id:
            view_ref = self.env.context.get("mass_edit_view_ref") or ""
            action_id = view_ref.split(",")[0]
        ServerAction = self.env["ir.actions.server"].sudo()
        return ServerAction.browse(int(action_id or 0) or []).exists()

    @api.model
    def default_get(self, fields):
        res = super().default_get(fields)
        server_action = self._get_mass_edit_action()
        # Compute items quantity
        # Compatibility with server_actions_domain
        active_ids = self.env.context.get("active_ids") or []
        original_active_ids = self.env.context.get("original_active_ids", active_ids)
        # Compute operation messages
        operation_description_info = False
        operation_description_warning = False
        operation_description_danger = False
        if len(active_ids) == len(original_active_ids):
            operation_description_info = self.env._(
                "The treatment will be processed on the %(amount)d selected record(s).",
                amount=len(active_ids),
            )
        elif len(original_active_ids):
            operation_description_warning = self.env._(
                "You have selected %(origin_amount)d record(s) that can not be processed.\n"
                "Only %(amount)d record(s) will be processed.",
                origin_amount=len(original_active_ids) - len(active_ids),
                amount=len(active_ids),
            )
        else:
            operation_description_danger = self.env._(
                "None of the %(amount)d record(s) you have selected can be processed.",
                amount=len(active_ids),
            )
        # Set values
        res.update(
            {
                "operation_description_info": operation_description_info,
                "operation_description_warning": operation_description_warning,
                "operation_description_danger": operation_description_danger,
                "message": server_action.mass_edit_message,
            }
        )
        for line in server_action.mass_edit_line_ids:
            res["selection__" + line.field_id.name] = "ignore"
        return res

    def onchange(self, values, field_names, fields_spec):
        """Hide the dynamic fields from the ORM, which doesn't know them"""
        server_action = self._get_mass_edit_action()
        if not server_action:
            return super().onchange(values, field_names, fields_spec)
        static_names = [name for name in field_names if name in self._fields]
        if field_names and not static_names:
            return {}
        res = super().onchange(
            {name: val for name, val in values.items() if name in self._fields},
            static_names,
            {name: spec for name, spec in fields_spec.items() if name in self._fields},
        )
        if not field_names:
            for field in server_action.mass_edit_line_ids.field_id:
                res["value"]["selection__" + field.name] = "ignore"
                res["value"].setdefault(field.name, self._get_empty_value(field))
        return res

    @api.model
    def _get_empty_value(self, field):
        return [] if field.ttype in ("one2many", "many2many") else False

    @api.model
    def _prepare_fields(self, line, field, field_info):
        result = {}
        # Add "selection field (set / add / remove / remove_m2m)
        if field.ttype == "many2many":
            selection = [
                ("ignore", self.env._("Don't touch")),
                ("set", self.env._("Set")),
                ("remove_m2m", self.env._("Remove")),
                ("add", self.env._("Add")),
            ]
        elif field.ttype == "one2many":
            selection = [
                ("ignore", self.env._("Don't touch")),
                ("set_o2m", self.env._("Set")),
                ("add_o2m", self.env._("Add")),
            ]
        else:
            selection = [
                ("ignore", self.env._("Don't touch")),
                ("set", self.env._("Set")),
                ("remove", self.env._("Remove")),
            ]
        result["selection__" + field.name] = {
            "type": "selection",
            "string": field_info["string"],
            "selection": selection,
        }
        # Add field info
        result[field.name] = field_info
        return result

    @api.model
    def _insert_field_in_arch(self, line, field, main_xml_group, **options):
        """Add the operation selector and the field to the wizard view.

        :return: the models and fields used by the inserted nodes
        """
        field_element, models_info = self._get_field_node(line, field, **options)
        if field_element is None:  # not accessible to the user
            return {}
        selection_name = "selection__" + field.name
        etree.SubElement(main_xml_group, "label", {"for": selection_name})
        div = etree.SubElement(main_xml_group, "div", {"class": "d-flex"})
        etree.SubElement(
            div,
            "field",
            {"name": selection_name, "required": "True", "class": "w-25"},
        )
        div.append(field_element)
        return models_info

    @api.model
    def _get_field_node(self, line, field, **options):
        """Process the field node as part of a form view of its own model, so that
        subviews and access rights are handled as in any other view.
        """
        field_vals = self._get_field_options(field)
        if line.widget_option:
            field_vals["widget"] = line.widget_option
        form = etree.Element("form")
        node = etree.SubElement(form, "field", field_vals)
        if field.ttype == "one2many":
            node.extend(self._get_one2many_subviews(field))
        IrUiView = self.env["ir.ui.view"]
        arch, models_info = IrUiView.postprocess_and_fields(
            form, model=field.model, **options
        )
        form = IrUiView._postprocess_access_rights(etree.fromstring(arch))
        node = form.find(f"./field[@name='{field.name}']")
        if node is not None:
            # Onchanges of the target model can't be run on the wizard
            node.attrib.pop("on_change", None)
            if field.ttype == "one2many":
                self._hide_inverse_field(node, field)
        return node, self._get_view_fields("form", models_info)

    @api.model
    def _get_one2many_subviews(self, field):
        """Return the subviews to embed in the field: the form of the comodel, and
        the list defined in the form of the model if the comodel has no list view
        (the list of the comodel is embedded by the view postprocessing).
        """
        subviews = []
        comodel = self.env[field.relation]
        form_arch, form_view = comodel._get_view(view_type="form")
        if form_view:
            subviews.append(form_arch)
        if not comodel._get_view(view_type="list")[1]:
            model_arch, dummy = self.env[field.model]._get_view(view_type="form")
            embedded_list = model_arch.find(f".//field[@name='{field.name}']/list")
            if embedded_list is not None:
                subviews.append(deepcopy(embedded_list))
        return subviews

    @api.model
    def _hide_inverse_field(self, node, field):
        """The inverse field, often required, is set when writing on the records"""
        inverse_name = getattr(
            self.env[field.model]._fields[field.name].base_field, "inverse_name", None
        )
        for inverse_node in node.xpath(
            "./*//field[@name=$name][count(ancestor::field)=1]", name=inverse_name or ""
        ):
            attribute = (
                "column_invisible"
                if inverse_node.getparent().tag == "list"
                else "invisible"
            )
            inverse_node.set(attribute, "True")
            inverse_node.set("required", "False")

    def _get_field_options(self, field):
        return {
            "name": field.name,
            "invisible": f"selection__{field.name} in ['ignore', 'remove']",
            "class": "w-75",
        }

    @api.model
    def get_view(self, view_id=None, view_type="form", **options):
        server_action = self._get_mass_edit_action()
        if not server_action:
            return super().get_view(view_id, view_type, **options)
        # Clean form_view_ref to avoid use that instead of this model view
        if self.env.context.get("form_view_ref"):
            self = self.with_context(form_view_ref=None)
        result = super().get_view(view_id, view_type, **options)
        arch = etree.fromstring(result["arch"])
        main_xml_group = arch.find('.//group[@name="group_field_list"]')
        if main_xml_group is None:
            return result
        view_models = {name: set(names) for name, names in result["models"].items()}
        for line in server_action.mass_edit_line_ids:
            models_info = self._insert_field_in_arch(
                line, line.field_id, main_xml_group, **options
            )
            for name, names in models_info.items():
                view_models.setdefault(name, set()).update(names)
        result["models"] = {name: tuple(names) for name, names in view_models.items()}
        result["arch"] = etree.tostring(arch, encoding="unicode")
        return result

    @api.model
    def fields_get(self, allfields=None, attributes=None):
        res = super().fields_get(allfields, attributes)
        server_action = self._get_mass_edit_action()
        if not server_action:
            return res
        TargetModel = self.env[server_action.model_id.model]
        fields_info = TargetModel.fields_get()
        for line in server_action.mass_edit_line_ids:
            field = line.field_id
            if field.name not in fields_info:  # not accessible to the user
                continue
            field_info = self._clean_check_company_field_domain(
                TargetModel, field, fields_info[field.name]
            )
            field_info["relation_field"] = False
            if not line.apply_domain and "domain" in field_info:
                field_info["domain"] = "[]"
            res.update(self._prepare_fields(line, field, field_info))
        return res

    @api.model
    def _clean_check_company_field_domain(self, TargetModel, field, field_info):
        """
        This method remove the field view domain added by Odoo for relational
        fields with check_company attribute to avoid error for non exists
        company_id or company_ids fields in wizard view.
        See _description_domain method in _Relational Class
        """
        field_class = TargetModel._fields[field.name]
        if not field_class.relational or not field_class.check_company or field.domain:
            return field_info
        field_info["domain"] = "[]"
        return field_info

    @api.model
    def _get_m2m_ids(self, commands):
        """Return the ids of the records selected through x2many commands"""
        ids = []
        for command in commands:
            if command[0] == Command.SET:
                ids += command[2]
            elif command[0] == Command.LINK:
                ids.append(command[1])
        return ids

    @api.model
    def _prepare_write_values(self, vals):
        """Convert the wizard values to the values to write on the records"""
        values = {}
        for key, operation in vals.items():
            if not key.startswith("selection__"):
                continue
            name = key.split("__", 1)[1]
            value = vals.get(name, False)
            if operation == "set":
                if isinstance(value, list | tuple):
                    # The web client sends LINK commands, which only add records
                    value = [Command.clear(), *value]
                values[name] = value
            elif operation == "add_o2m":
                values[name] = value or []
            elif operation == "set_o2m":
                values[name] = [Command.clear(), *(value or [])]
            elif operation == "remove":
                values[name] = False
            elif operation == "remove_m2m":
                ids = self._get_m2m_ids(value or [])
                values[name] = [Command.unlink(id_) for id_ in ids] or [Command.clear()]
            elif operation == "add":
                ids = self._get_m2m_ids(value or [])
                values[name] = [Command.link(id_) for id_ in ids] + [
                    command
                    for command in value or []
                    if command[0] in (Command.CREATE, Command.UPDATE)
                ]
        return values

    @api.model_create_multi
    def create(self, vals_list):
        server_action = self._get_mass_edit_action()
        active_ids = self.env.context.get("active_ids", [])
        if server_action and active_ids:
            TargetModel = self.env[server_action.model_id.model]
            target_records = TargetModel.browse(active_ids).with_context(mass_edit=True)
            for vals in vals_list:
                values = self._prepare_write_values(vals)
                if not values:
                    continue
                self._check_configured_fields(server_action, values)
                if vals.get("write_record_by_record"):
                    for target_record in target_records:
                        self._write_record(server_action, target_record, values)
                else:
                    target_records.write(values)
        return super().create([{}])

    @api.model
    def _check_configured_fields(self, server_action, values):
        """Only the fields configured on the server action can be edited"""
        allowed = set(server_action.mass_edit_line_ids.field_id.mapped("name"))
        forbidden = sorted(values.keys() - allowed)
        if forbidden:
            raise UserError(
                self.env._(
                    "These fields can't be edited with the action %(action)s: "
                    "%(fields)s",
                    action=server_action.name,
                    fields=", ".join(forbidden),
                )
            )

    @api.model
    def _write_record(self, server_action, record, values):
        """Write on a single record, naming it in the error message if any"""
        try:
            with self.env.cr.savepoint():
                record.write(values)
        except (UserError, IntegrityError) as error:
            message = (
                record._sql_error_to_message(error)
                if isinstance(error, IntegrityError)
                else str(error)
            )
            raise UserError(
                self.env._(
                    'Failed to process the %(model_name)s  "%(name)s" '
                    "[id: %(id)s]:\n\n%(ue)s",
                    model_name=server_action.model_id.name,
                    name=record.display_name,
                    id=record.id,
                    ue=message,
                )
            ) from error

    def _prepare_create_values(self, vals_list):
        """Override the ORM, which would add the default values of the dynamic
        fields. The wizard is always created empty.
        """
        return vals_list

    def read(self, fields=None, load="_classic_read"):
        """Add the dynamic fields, unknown by the ORM, to the result"""
        fields = fields or list(self._fields)
        real_fields = [name for name in fields if name in self._fields]
        result = super().read(real_fields or ["id"], load=load)
        target_fields = self._get_mass_edit_action().mass_edit_line_ids.field_id
        empty_values = {
            field.name: self._get_empty_value(field) for field in target_fields
        }
        for vals in result:
            for name in fields:
                vals.setdefault(name, empty_values.get(name, False))
        return result

    def button_apply(self):
        self.ensure_one()
