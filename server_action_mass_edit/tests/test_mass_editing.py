# Copyright 2016 Serpent Consulting Services Pvt. Ltd. (support@serpentcs.com)
# Copyright 2018 Aitor Bouzas <aitor.bouzas@adaptivecity.com)
# Copyrithg 2020 Iván Todorovich <ivan.todorovich@gmail.com>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from ast import literal_eval

from lxml import etree

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, common, new_test_user
from odoo.tools.convert import convert_file
from odoo.tools.misc import mute_logger

from odoo.addons.base.models.ir_actions import IrActionsServer


def fake_onchange_model_id(self):
    result = {
        "warning": {
            "title": "This is a fake onchange",
        },
    }
    return result


@common.tagged("-at_install", "post_install")
class TestMassEditing(common.TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not cls.env.ref("server_action_mass_edit.mass_editing_user", False):
            # Database without demo data
            convert_file(
                cls.env,
                "server_action_mass_edit",
                "demo/mass_editing.xml",
                {},
                mode="init",
            )

    def setUp(self):
        super().setUp()

        self.MassEditingWizard = self.env["mass.editing.wizard"]
        self.ResPartnerIndustry = self.env["res.partner.industry"]
        self.ResPartner = self.env["res.partner"]
        self.ResLang = self.env["res.lang"]
        self.IrActionsActWindow = self.env["ir.actions.act_window"]

        self.mass_editing_user = self.env.ref(
            "server_action_mass_edit.mass_editing_user"
        )
        self.mass_editing_partner = self.env.ref(
            "server_action_mass_edit.mass_editing_partner"
        )
        self.mass_editing_partner_industry = self.env.ref(
            "server_action_mass_edit.mass_editing_partner_industry"
        )
        user_admin = self.env.ref("base.user_admin")
        user_demo = self.env.ref("base.user_demo", False) or user_admin
        self.users = self.env["res.users"].search(
            [("id", "not in", (user_admin.id, user_demo.id))]
        )
        self.user = new_test_user(
            self.env,
            login="test-mass_editing-user",
            groups="base.group_system",
        )
        self.partner_industry = self._create_partner_industry()
        self.invoice_partner = self._create_invoice_partner()

    def _create_partner_industry(self):
        """Create a Partner Industry."""
        # Loads German to work with translations
        self.ResLang._activate_lang("de_DE")
        # Creating the industry in English
        partner_industry = self.ResPartnerIndustry.create(
            {"name": "Ambassador", "full_name": "Amb."}
        )
        # Adding translated terms
        partner_industry.with_context(lang="de_DE").write(
            {"name": "Botschafter", "full_name": "Bots."}
        )
        return partner_industry

    def _create_invoice_partner(self):
        invoice_partner = self.ResPartner.create(
            {
                "type": "invoice",
            }
        )
        return invoice_partner

    def _create_wizard_and_apply_values(self, server_action, items, vals):
        action = server_action.with_context(
            active_model=items._name,
            active_ids=items.ids,
        ).run()
        wizard = (
            self.env[action["res_model"]]
            .with_context(
                **literal_eval(action["context"]),
            )
            .create(vals)
        )
        wizard.button_apply()
        return wizard

    def test_wzd_default_get(self):
        """Test whether `operation_description_danger` is correct"""
        wzd_obj = self.MassEditingWizard.with_context(
            server_action_id=self.mass_editing_user.id,
            active_ids=[1],
            original_active_ids=[1],
        )
        result = wzd_obj.default_get(
            fields=[],
        )
        self.assertEqual(
            result["operation_description_info"],
            "The treatment will be processed on the 1 selected record(s).",
        )
        self.assertFalse(
            result["operation_description_warning"],
        )
        self.assertFalse(
            result["operation_description_danger"],
        )

        result = wzd_obj.with_context(active_ids=[]).default_get(
            fields=[],
        )
        self.assertFalse(
            result["operation_description_info"],
        )
        self.assertEqual(
            result["operation_description_warning"],
            (
                "You have selected 1 record(s) that can not be processed.\n"
                "Only 0 record(s) will be processed."
            ),
        )
        self.assertFalse(
            result["operation_description_danger"],
        )

        result = wzd_obj.with_context(original_active_ids=[]).default_get(
            fields=[],
        )
        self.assertFalse(
            result["operation_description_info"],
        )
        self.assertFalse(
            result["operation_description_warning"],
        )
        self.assertEqual(
            result["operation_description_danger"],
            "None of the 1 record(s) you have selected can be processed.",
        )

    def test_wiz_fields_view_get(self):
        """Test whether fields_view_get method returns arch.
        with dynamic fields.
        """
        result = self.MassEditingWizard.with_context(
            active_ids=[],
        ).get_view()
        arch = result.get("arch", "")
        self.assertTrue(
            "selection__email" not in arch,
            "Fields view get must return architecture w/o fieldscreated dynamicaly",
        )

        result = self.MassEditingWizard.with_context(
            server_action_id=self.mass_editing_user.id,
            active_ids=[],
        ).get_view()
        arch = result.get("arch", "")
        self.assertTrue(
            "selection__email" in arch,
            "Fields view get must return architecture with fieldscreated dynamicaly",
        )

    def test_get_view_embedded_list(self):
        """The one2many list comes from the comodel, or from the model form"""
        wizard = self.MassEditingWizard.with_context(
            server_action_id=self.mass_editing_user.id
        )
        arch = etree.fromstring(wizard.get_view()["arch"])
        self.assertTrue(arch.xpath("//field[@name='bank_ids']/list"))
        # The inverse field is set by the wizard, it must not be asked for
        inverse_nodes = arch.xpath(
            "//field[@name='bank_ids']/form//field[@name='partner_id']"
        )
        self.assertEqual([n.get("invisible") for n in inverse_nodes], ["True"])
        # Without a list view on the comodel, use the one embedded in the form
        self.env["ir.ui.view"].search([("model", "=", "res.partner.bank")]).unlink()
        self.env["ir.ui.view"].create(
            {
                "name": "Test user form",
                "model": "res.users",
                "priority": 0,
                "arch": """<form><field name="bank_ids">
                    <list editable="top"><field name="acc_number"/></list>
                </field></form>""",
            }
        )
        arch = etree.fromstring(wizard.get_view()["arch"])
        self.assertTrue(arch.xpath("//field[@name='bank_ids']/list[@editable='top']"))

    def _get_action_context(self, server_action, records):
        action = server_action.with_context(
            active_model=records._name, active_ids=records.ids
        ).run()
        return literal_eval(action["context"])

    def test_web_client_get_views(self):
        """The web client only sends the lang and *_view_ref context keys"""
        context = self._get_action_context(self.mass_editing_user, self.user)
        view_context = {k: v for k, v in context.items() if k.endswith("_view_ref")}
        result = self.MassEditingWizard.with_context(**view_context).get_views(
            [(False, "form")]
        )
        self.assertIn("selection__email", result["views"]["form"]["arch"])
        wizard_fields = result["models"]["mass.editing.wizard"]["fields"]
        self.assertEqual(wizard_fields["email"]["type"], "char")
        self.assertIn("acc_number", result["models"]["res.partner.bank"]["fields"])
        # Changing the lines must change the key of the web client cache
        self.mass_editing_user.mass_edit_line_ids[0].unlink()
        new_context = self._get_action_context(self.mass_editing_user, self.user)
        self.assertNotEqual(
            new_context["mass_edit_view_ref"], context["mass_edit_view_ref"]
        )

    def test_web_client_apply(self):
        """Fill in the wizard the way the web client does"""
        tags = self.env["res.partner.category"].create(
            [{"name": "Old"}, {"name": "New"}]
        )
        self.user.category_id = tags[0]
        context = self._get_action_context(self.mass_editing_user, self.user)
        wizard = self.MassEditingWizard.with_context(**context)
        spec = {
            name: {} for name in ("message", "selection__email", "email", "category_id")
        }
        values = wizard.onchange({}, [], spec)["value"]
        self.assertEqual(values["selection__email"], "ignore")
        self.assertEqual(values["category_id"], [])
        self.assertEqual(wizard.onchange(values, ["selection__email"], spec), {})
        values.update(
            {
                "selection__email": "set",
                "email": "form@example.com",
                "selection__category_id": "set",
                "category_id": [Command.link(tags[1].id)],
            }
        )
        result = wizard.web_save(values, spec)
        self.assertEqual(result[0]["category_id"], [])
        self.assertEqual(self.user.email, "form@example.com")
        self.assertEqual(self.user.category_id, tags[1])

    def test_m2m_link_commands(self):
        """The web client sends LINK commands rather than SET ones"""
        tags = self.env["res.partner.category"].create(
            [{"name": "A"}, {"name": "B"}, {"name": "C"}]
        )
        self.user.category_id = tags[0]
        for operation, commands, expected in (
            ("add", [Command.link(tags[1].id)], tags[0] + tags[1]),
            ("remove_m2m", [Command.link(tags[0].id)], tags[1]),
            ("set", [Command.link(tags[2].id)], tags[2]),
            ("add", [], tags[2]),
            ("remove_m2m", [], tags.browse()),
        ):
            vals = {"selection__category_id": operation, "category_id": commands}
            self._create_wizard_and_apply_values(
                self.mass_editing_user, self.user, vals
            )
            self.assertEqual(self.user.category_id, expected, operation)

    def test_wzd_clean_check_company_field_domain(self):
        """
        Test company field domain replacement
        """
        model_name = "res.partner"
        field_domain = [
            ("model", "=", model_name),
            ("name", "=", "company_id"),
        ]
        field = self.env["ir.model.fields"].search(
            field_domain,
        )
        field_info = {
            "name": "company_id",
        }
        result = self.MassEditingWizard._clean_check_company_field_domain(
            self.env[model_name],
            field=field,
            field_info=field_info,
        )
        self.assertDictEqual(
            result,
            field_info,
        )

        model_name = "res.partner"
        field_name = "parent_id"
        field_domain = [
            ("model", "=", model_name),
            ("name", "=", field_name),
        ]
        field = self.env["ir.model.fields"].search(
            field_domain,
        )
        field_info = {
            "name": field_name,
        }
        model = self.env[model_name]
        model._fields[field_name].check_company = True
        result = self.MassEditingWizard._clean_check_company_field_domain(
            model,
            field=field,
            field_info=field_info,
        )
        self.assertEqual(
            result.get("domain"),
            "[]",
        )

    def test_wiz_read_fields(self):
        """Test whether read method returns all fields or not."""
        fields = self.MassEditingWizard.with_context(
            server_action_id=self.mass_editing_user.id,
            active_ids=[],
        ).fields_get()
        fields = list(fields.keys())
        # add a real field
        fields.append("display_name")
        vals = {"selection__email": "remove", "selection__phone": "remove"}
        mass_wizard = self._create_wizard_and_apply_values(
            self.mass_editing_user, self.users, vals
        )
        result = mass_wizard.read(fields)[0]
        self.assertTrue(
            all([field in result for field in fields]), "Read must return all fields."
        )

        result = mass_wizard.read(fields=[])[0]
        self.assertTrue(
            "selection__email" not in result,
        )

    def test_mass_edit_partner_industry(self):
        """Test Case for MASS EDITING which will check if translation
        was loaded for new partner industry, and if they are removed
        as well as the value for the full name for the partner industry."""
        self.assertEqual(
            self.partner_industry.with_context(lang="de_DE").full_name,
            "Bots.",
            "Translation for Partner Industry's Full Name was not loaded properly.",
        )
        # Removing partner industry with mass edit action
        vals = {"selection__full_name": "remove"}
        self._create_wizard_and_apply_values(
            self.mass_editing_partner_industry, self.partner_industry, vals
        )
        self.assertEqual(
            self.partner_industry.full_name,
            False,
            "Partner Industry's Full Name should be removed.",
        )
        # Checking if translations were also removed
        self.assertEqual(
            self.partner_industry.with_context(lang="de_DE").full_name,
            False,
            "Translation for Partner Industry's Full Name was not removed properly.",
        )

    def test_mass_edit_email(self):
        """Test Case for MASS EDITING which will remove and after add
        User's email and will assert the same."""
        # Remove email and phone
        vals = {"selection__email": "remove", "selection__phone": "remove"}
        self._create_wizard_and_apply_values(self.mass_editing_user, self.user, vals)
        self.assertEqual(self.user.email, False, "User's Email should be removed.")
        # Set email address
        vals = {"selection__email": "set", "email": "sample@mycompany.com"}
        self._create_wizard_and_apply_values(self.mass_editing_user, self.user, vals)
        self.assertNotEqual(self.user.email, False, "User's Email should be set.")

    def test_mass_edit_o2m_banks(self):
        """Test Case for MASS EDITING which will remove and add
        Partner's bank o2m."""
        # Set another bank (must replace existing one)
        bank_vals = {"acc_number": "account number"}
        self.user.write(
            {
                "bank_ids": [(6, 0, []), (0, 0, bank_vals)],
            }
        )
        vals = {
            "selection__bank_ids": "set_o2m",
            "bank_ids": [(0, 0, dict(bank_vals, acc_number="new number"))],
        }
        self._create_wizard_and_apply_values(self.mass_editing_user, self.user, vals)
        self.assertEqual(self.user.bank_ids.acc_number, "new number")
        # Add bank (must keep existing one)
        vals = {
            "selection__bank_ids": "add_o2m",
            "bank_ids": [(0, 0, dict(bank_vals, acc_number="new number2"))],
        }
        self._create_wizard_and_apply_values(self.mass_editing_user, self.user, vals)
        self.assertEqual(
            self.user.bank_ids.mapped("acc_number"), ["new number", "new number2"]
        )
        # Set empty list (must remove all banks)
        vals = {"selection__bank_ids": "set_o2m"}
        self._create_wizard_and_apply_values(self.mass_editing_user, self.user, vals)
        self.assertFalse(self.user.bank_ids)

    def test_mass_edit_m2m_categ(self):
        """Test Case for MASS EDITING which will remove and add
        Partner's category m2m."""
        # Remove m2m categories
        vals = {"selection__category_id": "remove_m2m"}
        self._create_wizard_and_apply_values(self.mass_editing_user, self.user, vals)
        self.assertNotEqual(
            self.user.category_id, False, "User's category should be removed."
        )
        # Add m2m categories
        dist_categ_id, vend_categ_id = (
            self.env["res.partner.category"]
            .create([{"name": "Distributor"}, {"name": "Vendor"}])
            .ids
        )
        vals = {
            "selection__category_id": "add",
            "category_id": [[6, 0, [dist_categ_id, vend_categ_id]]],
        }
        self._create_wizard_and_apply_values(self.mass_editing_user, self.user, vals)
        self.assertTrue(
            all(
                item in self.user.category_id.ids
                for item in [dist_categ_id, vend_categ_id]
            ),
            "Partner's category should be added.",
        )
        # Remove one m2m category
        vals = {
            "selection__category_id": "remove_m2m",
            "category_id": [[6, 0, [vend_categ_id]]],
        }
        self._create_wizard_and_apply_values(self.mass_editing_user, self.user, vals)
        self.assertTrue(
            [dist_categ_id] == self.user.category_id.ids,
            "User's category should be removed.",
        )

    def test_check_field_model_constraint(self):
        """Test that it's not possible to create inconsistent mass edit actions"""
        with self.assertRaises(ValidationError):
            self.mass_editing_user.write(
                {"model_id": self.env.ref("base.model_res_country").id}
            )

    def test_onchanges(self):
        """Test that form onchanges do what they're supposed to"""
        # Test change on server_action.model_id : clear mass_edit_line_ids
        server_action_form = Form(self.mass_editing_user)
        self.assertGreater(
            len(server_action_form.mass_edit_line_ids),
            0,
            "Mass Editing User demo data should have lines",
        )
        server_action_form.model_id = self.env.ref("base.model_res_country")
        self.assertEqual(
            len(server_action_form.mass_edit_line_ids),
            0,
            "Mass edit lines should be removed when changing model",
        )
        # Test change on mass_edit_line field_id : set widget_option
        mass_edit_line_form = Form(
            self.env.ref("server_action_mass_edit.mass_editing_user_line_1")
        )
        mass_edit_line_form.field_id = self.env.ref(
            "base.field_res_partner__category_id"
        )
        self.assertEqual(mass_edit_line_form.widget_option, "many2many_tags")
        mass_edit_line_form.field_id = self.env.ref(
            "base.field_res_partner__image_1920"
        )
        self.assertEqual(mass_edit_line_form.widget_option, "image")
        mass_edit_line_form.field_id = self.env.ref("base.field_res_company__logo")
        self.assertEqual(mass_edit_line_form.widget_option, "image")
        # binary
        mass_edit_line_form.field_id = self.env.ref("base.field_ir_attachment__datas")
        self.assertEqual(mass_edit_line_form.widget_option, False)

        mass_edit_line_form.field_id = self.env.ref("base.field_res_users__country_id")
        self.assertFalse(mass_edit_line_form.widget_option)

    def test_onchange_model_id(self):
        """Test super call of `_onchange_model_id`"""

        IrActionsServer._onchange_model_id = fake_onchange_model_id
        result = self.env["ir.actions.server"]._onchange_model_id()
        self.assertEqual(
            result,
            fake_onchange_model_id(self),
        )

        del IrActionsServer._onchange_model_id
        result = self.env["ir.actions.server"]._onchange_model_id()
        self.assertEqual(
            result,
            None,
        )

    def test_only_configured_fields(self):
        """Fields missing from the action lines can't be written"""
        partner = self.invoice_partner
        vals = {"selection__email": "set", "email": "injected@example.com"}
        with self.assertRaisesRegex(UserError, "can't be edited.*email"):
            self._create_wizard_and_apply_values(
                self.mass_editing_partner, partner, vals
            )
        self.assertFalse(partner.email)
        # Fields left untouched are ignored
        vals["selection__email"] = "ignore"
        self._create_wizard_and_apply_values(self.mass_editing_partner, partner, vals)
        self.assertFalse(partner.email)

    def test_background_usage_warning(self):
        """The wizard can't be opened in the background"""
        action = self.mass_editing_partner
        self.assertFalse(action.warning)
        action.usage = "ir_cron"
        self.assertIn("open a wizard", action.warning)

    def test_mass_edit_partner_user_error(self):
        vals = {
            "selection__parent_id": "set",
            "parent_id": self.invoice_partner.id,
            "write_record_by_record": True,
        }
        action = self.mass_editing_partner.with_context(
            active_model=self.invoice_partner._name,
            active_ids=self.invoice_partner.ids,
        ).run()
        with self.assertRaisesRegex(UserError, "Failed to process the Contact"):
            self.env[action["res_model"]].with_context(
                **literal_eval(action["context"]),
            ).create(vals)

    def test_mass_edit_partner_sql_error(self):
        vals = {
            "selection__type": "set",
            "type": "contact",
            "write_record_by_record": True,
            "selection__name": "remove",
        }
        action = self.mass_editing_partner.with_context(
            active_model=self.invoice_partner._name,
            active_ids=self.invoice_partner.ids,
        ).run()
        with (
            self.assertRaisesRegex(UserError, "Failed to process the Contact"),
            mute_logger("odoo.sql_db"),
        ):
            self.env[action["res_model"]].with_context(
                **literal_eval(action["context"]),
            ).create(vals)
