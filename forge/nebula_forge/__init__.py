"""The Forge: installs and updates the base of a Nebula server, from the server itself (ADR 0038).

The owner only ever types nebula: the CLI hands the commands of the base over to forge/bin/nebula-forge.
One module per domain, so that each part of the Forge changes on its own:

    cli         the arguments and the commands, and the refusal without root
    paths       where the Forge keeps its files, each replaceable by a NEBULA_FORGE_* variable for the tests
    errors      the errors the Forge reports, without a traceback
    config      the configuration of the installation, readable by root alone (replaces the inventory and the Vault)
    passwords   the digests of the passwords, computed on the server
    state       the resume state, step by step, and the lock against a second Forge
    apply       Ansible, pinned in an isolated environment, applying the roles in a local connection
    update      sudo nebula update: the new version found, verified, confirmed, applied by its own Forge, migrated,
                then the Checkup; --check notes it for the Observatory; --from applies a local archive
    migrations  what a version changes beyond its roles, one module each, played by update-apply
    status      /etc/nebula/forge-status.json: what the Observatory may know of the base
    install     sudo nebula install: the assistant, its ordered steps (STEPS) and what a step reaches (Context)
    interact    what the assistant says and asks: questions, confirmations, secrets without echo, clear screen
    session     the session of the installation, a service of root that survives the cut of SSH
    system      the programs of the system the steps run
    preflight   the first step: the blocking conditions, and the corrections accepted by the owner
    doctor      the Checkup: reads the server, changes nothing, says check by check whether it is safe
    cloudflare  the step Cloudflare and sudo nebula configure cloudflare: the API called with an administrator token held
                in memory alone, the limited tokens kept
    release     the bootstrap pasted in SSH (nebula-bootstrap.py): on its own, it imports nothing of the package

Only the Python standard library is used.
"""
