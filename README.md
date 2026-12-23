# Mass Edit for Odoo 19

Edit many records at once, on any Odoo model, from the *Actions* menu. > **This is an upgrade of an existing module, not an original work.** `server_action_mass_edit` was created by its authors and the Odoo Community Association (OCA), and is published in [OCA/server-ux](https://github.com/OCA/server-ux/tree/16.0/server_action_mass_edit). This repository showcases its port from Odoo 16 to Odoo 19. It is not an official OCA release.

![Mass edit wizard](server_action_mass_edit/static/description/mass_editing-wizard_form.png)

## Install

1. Clone this repository and add its folder to the Odoo `addons_path`.
2. Update the apps list, then install **Mass Editing** (it only depends on `base`).

Configuration, usage and webhook setup are described in the [module documentation](server_action_mass_edit/README.rst).

## Tests

`ci/runbot.sh` runs the checks of an Odoo Runbot build: install and upgrade with the module tests, with and without demo data, failing on any warning or error. It then starts Odoo and runs the Bruno webhook collection.

```bash
npm install -g @usebruno/cli@4.4.0
PGUSER=odoo ODOO_BIN=/path/to/odoo/odoo-bin ci/runbot.sh
```

It creates databases with a unique name and drops them at the end. Logs and the Bruno report are written to `ci-results/`. Set `BASE_PORT` if ports 8180 to 8187 are in use. GitHub Actions runs the same script on every push and pull request.

To run the module on a Runbot server, follow the [Runbot guide](docs/RUNBOT.md).

### Webhooks in the Bruno app

Use a test database with `server_action_mass_edit`, `base_automation` and `contacts` installed.

1. Start the receiver of the outgoing webhooks: `python3 ci/webhook_receiver.py 8187`
2. Create the test records, which prints the values Bruno needs: `odoo-bin shell -d <database> < ci/webhook_setup.py`
3. In Bruno, open the `bruno` folder, select the `local` environment and fill in those values, the URL, the database and the password.
4. Run the collection.

| Requests | What is checked |
| --- | --- |
| 03, 04 | An incoming webhook sets the email and adds a tag on two contacts, and leaves the phone untouched |
| 05 | The mass edit sends one outgoing webhook per contact |
| 06, 07 | The remove operation empties a field |
| 08, 09 | A field missing from the action is refused and nothing is written |
| 10, 11 | An unknown contact or webhook is refused |

## Credits

All credit for the module goes to its original authors:

- Serpent Consulting Services Pvt. Ltd.
- [Tecnativa](https://www.tecnativa.com)
- [GRAP](http://www.grap.coop)
- Iván Todorovich
- [Odoo Community Association (OCA)](https://odoo-community.org)

The individual contributors are listed in the [module documentation](server_action_mass_edit/README.rst#contributors).

[@kamerep](https://github.com/kamerep) only maintains this Odoo 19 port: the upgrade, two safety checks for webhooks, and the Bruno and Runbot tests.

## License

[AGPL-3.0 or later](http://www.gnu.org/licenses/agpl-3.0-standalone.html), the license of the original module.
