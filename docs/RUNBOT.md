# Run the module on Odoo Runbot

These steps follow the [Runbot 19.0 guide](https://github.com/odoo/runbot/tree/19.0#readme). Runbot runs the module tests in Docker. The Bruno webhook tests are not part of it: they run with `ci/runbot.sh` and in GitHub Actions.

Runbot deletes folders and drops databases to free space. Install it on a dedicated server, never on one that holds real Odoo data.

## 1. Install Runbot

On a dedicated Ubuntu server with PostgreSQL and the [Odoo source requirements](https://www.odoo.com/documentation/19.0/administration/on_premise/source.html) installed:

```bash
sudo apt-get install docker.io python3-unidiff python3-docker python3-matplotlib
sudo adduser runbot
sudo -u postgres createuser -d runbot
sudo adduser runbot docker
sudo systemctl restart docker

sudo -iu runbot
mkdir -p ~/odoo/logs ~/bin && cd ~/odoo
git clone --depth=1 --branch=19.0 https://github.com/odoo/odoo.git
git clone --branch=19.0 https://github.com/odoo/runbot.git
cp -r runbot/runbot/example_scripts/runbot ~/bin/runbot
sed -i "s/runbot.domain.com/runbot.example.com/" ~/bin/runbot/builder.sh   # your domain
docker ps   # must work without error
exit
```

Create the three services and start the web interface:

```bash
sudo cp /home/runbot/odoo/runbot/runbot/example_scripts/services/* /etc/systemd/system/
sudo sed -i "s/runbot_user/runbot/" /etc/systemd/system/{runbot,leader,builder}.service
sudo systemctl daemon-reload
sudo systemctl enable runbot leader builder
sudo systemctl start runbot
```

Open `http://<server>:8069/web`, install the **Runbot** module if needed, log in as `admin` / `admin` and change that password. Then start the other two services:

```bash
sudo systemctl start leader builder
```

The builder first builds the default Docker image, which takes a while.

## 2. Add the repositories

In *Runbot > Settings > Repositories*, create both in the same project (`R&D`), so that Runbot can pair them:

| Field | Odoo | Mass Edit |
| --- | --- | --- |
| Name | `odoo` | `mass_edit` |
| Remotes | `https://github.com/odoo/odoo.git` | `https://github.com/kamerep/mass_edit.git` |
| Modules to install | `-*` | `-*,server_action_mass_edit` |
| Server files | `odoo-bin` | empty |
| Manifest files | `__manifest__.py` | `__manifest__.py` |
| Addons paths | `addons,odoo/addons` | empty (repository root) |
| Mode | Poll | Poll |

## 3. Create the build configuration

1. *Runbot > Configs > Build Config Steps*: create a step `mass_edit` of type install, with *Test enable* checked and *Test tags* set to `/server_action_mass_edit`. Set *Demo data* to *With Demo* or *Without Demo*: the tests pass in both cases.
2. *Runbot > Configs > Build Config*: create `Mass Edit` with that step.
3. *Runbot > Triggers*: create `Mass Edit`, with *Triggers* `mass_edit`, *Dependencies* `odoo` and *Config* `Mass Edit`.

## 4. Pair the main branch with Odoo 19.0

Runbot finds the Odoo version from the branch name. It does not recognise `main` and would test it with the Odoo `master` branch.

Once both repositories are fetched, open the `main` bundle and set *Forced base bundle* to `19.0`. Name the other branches `19.0-something` and Runbot pairs them by itself.

## 5. Run a build

1. In *Runbot > Hosts*, open your host and make sure that *Reserved* (*Only accept assigned build*) is off, otherwise builds stay pending.
2. Open the `main` bundle on the Runbot home page and click *Force new batch* (the refresh icon).
3. The build starts about one minute later. Green means that the tests passed without warnings.

New commits are picked up by polling, every five minutes at most. To build on each push instead, set the `mass_edit` repository to *Hook* mode, and add a webhook in its GitHub settings with the URL `https://<runbot domain>/runbot/hook`, the content type `application/json`, and the same secret as in the *Webhook secret* field of the remote.
