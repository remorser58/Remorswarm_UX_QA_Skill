# Moving from Remorsearch to Remorswarm

Remorswarm is the current installable product. Research, persona QA, ergonomics and the improvement loop ship together in one `remorswarm/` skill folder. The former Remorsearch checkout, installation and repository are not dependencies of that folder.

The separate `remorsearch_UX_QA` repository is retained as a private research archive. It preserves historical source, branches, validation records and release artifacts; it is not an installation or update channel for the current product.

## Install the current product

Use the [current installation instructions](../../README.md#install) or the [Remorswarm releases](https://github.com/remorser58/Remorswarm_UX_QA_Skill/releases). The installer, release manifest, `remorswarm.zip` and updater belong to this Remorswarm repository.

The main package includes its search reference toolkit. The optional React design-system companion is separate from the primary skill and is not a Remorsearch dependency. Host tools and the documented Python, Node.js and browser requirements still apply.

## Move an existing installation

1. Preserve the existing `remorsearch-ux-qa` folder and its local research or run records before changing the host's skill discovery paths.
2. Install Remorswarm from the current instructions. The release bundle contains a single discoverable `SKILL.md` in its `remorswarm/` folder.
3. Verify the new installation and confirm that the host can discover `/remorswarm`. For an extracted release bundle, the bundled `scripts/remorswarm.py verify` and `scripts/remorswarm.py smoke` commands check integrity and the packaged offline smoke cases.
4. After the new skill works, move the old `remorsearch-ux-qa` installation outside the host's skill directories. Keep it as a backup instead of leaving two active skill entries.
5. Update configuration names from the `REMORSEARCH_` prefix to `REMORSWARM_`. Historical checksummed records retain their original paths and identifiers; do not rewrite them as if a current run produced them.

The old updater expects the old release filename. Reinstall from Remorswarm rather than changing an old manifest or asking the archived repository to supply current releases. See [release and update details](../release.md).

## Historical research and current evidence

Historical validation records and unfinished research branches remain in the private archive for reproducibility. Their results describe the versions, cases and limits recorded at the time. They do not become validation results for the current Remorswarm release.

The current product's supported behavior and verification limits are documented in this repository. Access to the private research archive is not required to install, update or use Remorswarm.
