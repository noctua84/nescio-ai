# Changelog

## [1.14.0](https://github.com/noctua84/nescio-ai/compare/v1.13.0...v1.14.0) (2027-01-01)


### Features

* add ui-auditor (zeuxis) UI QA agent and VERIFY Step 2a ([#309](https://github.com/noctua84/nescio-ai/issues/309)) ([046e3dc](https://github.com/noctua84/nescio-ai/commit/046e3dcf65e6ceff21e3ab6aa63b85b5007ea796))
* re-evaluate plans after every amendment ([#312](https://github.com/noctua84/nescio-ai/issues/312)) ([1637610](https://github.com/noctua84/nescio-ai/commit/163761000540ef7cd9f270210f08ac36f3c9498c))


### Bug Fixes

* carry LF line-ending policy into synced instances ([#311](https://github.com/noctua84/nescio-ai/issues/311)) ([e67c6a2](https://github.com/noctua84/nescio-ai/commit/e67c6a2a49816cd97d6864fc22d73d71626dbd5b))
* **readiness:** refresh dates without changing CRLF line endings ([#308](https://github.com/noctua84/nescio-ai/issues/308)) ([0b0f728](https://github.com/noctua84/nescio-ai/commit/0b0f728a7db66ae6dea8094c62ba89e5b3e0f663))

## [1.13.0](https://github.com/noctua84/nescio-ai/compare/v1.12.0...v1.13.0) (2026-12-26)


### Features

* mandatory QA verdict before any PR (pre-PR QA gate) ([#304](https://github.com/noctua84/nescio-ai/issues/304)) ([0aabbef](https://github.com/noctua84/nescio-ai/commit/0aabbefff0928089b99cbc6dbf4ad66d74e7d5a1))
* raise module tripwire to 600 lines ([#301](https://github.com/noctua84/nescio-ai/issues/301)) ([fd75f91](https://github.com/noctua84/nescio-ai/commit/fd75f9182048e7ca2768ca1b1acd2240141212ba))


### Bug Fixes

* stop the review exhausting its turn budget on large PRs ([#306](https://github.com/noctua84/nescio-ai/issues/306)) ([e2bb9c3](https://github.com/noctua84/nescio-ai/commit/e2bb9c325e74a27af867d58de702053576dd398c))

## [1.12.0](https://github.com/noctua84/nescio-ai/compare/v1.11.0...v1.12.0) (2026-12-23)


### Features

* [impl] compact builder tiers earlier with autoCompactWindow ([#256](https://github.com/noctua84/nescio-ai/issues/256)) ([7f12675](https://github.com/noctua84/nescio-ai/commit/7f12675907eb2e085a0377c314195175bfe920fd))
* add dreaming design and /dream session-review extractor ([#250](https://github.com/noctua84/nescio-ai/issues/250)) ([3490985](https://github.com/noctua84/nescio-ai/commit/34909859a359c4356bfa02241b16f6dde58eb3b8))
* add QA severity trend to dream proposals ([#268](https://github.com/noctua84/nescio-ai/issues/268)) ([de5f33b](https://github.com/noctua84/nescio-ai/commit/de5f33b78c1d27aed33abdb1394c525c63ab0076))
* calibrate module gate to crossing/growth, add test-file tripwire ([#257](https://github.com/noctua84/nescio-ai/issues/257)) ([0470faf](https://github.com/noctua84/nescio-ai/commit/0470faf96b322128da437f14c64faec104eef91d))
* make the crew approachable from other harnesses (Codex CLI) ([#287](https://github.com/noctua84/nescio-ai/issues/287)) ([afbd31a](https://github.com/noctua84/nescio-ai/commit/afbd31a619c7c79dcf7a290e39210275d323c519))
* **memory:** optional pass-through frontmatter in the promote writer ([#245](https://github.com/noctua84/nescio-ai/issues/245)) ([d47685e](https://github.com/noctua84/nescio-ai/commit/d47685e39e4165abdf307fdc4e3dc129f87fac74))
* PreToolUse check-file guard for the CI-gate agent + tool-guards design note ([#251](https://github.com/noctua84/nescio-ai/issues/251)) ([406d3b4](https://github.com/noctua84/nescio-ai/commit/406d3b4b868deeef21813e39bdf7af42e639b3c8))
* PreToolUse spawn guard for the planner agent ([#282](https://github.com/noctua84/nescio-ai/issues/282)) ([f28e7eb](https://github.com/noctua84/nescio-ai/commit/f28e7eb914e6667604b15cbe9b65b93923bfbe88))
* record model and context window size in Stop trail ([#290](https://github.com/noctua84/nescio-ai/issues/290)) ([bd0dcac](https://github.com/noctua84/nescio-ai/commit/bd0dcacfa329c9497c749d4c613135c87ade5449))
* stack skills pilot — python-fastapi skill read by builders ([#286](https://github.com/noctua84/nescio-ai/issues/286)) ([4bb0a32](https://github.com/noctua84/nescio-ai/commit/4bb0a320981c9fb0d126b82cd9b00f388285f8bc))


### Bug Fixes

* [fix] keep builders in their own checkout and make deferred reds PARTIAL ([#283](https://github.com/noctua84/nescio-ai/issues/283)) ([74e91e9](https://github.com/noctua84/nescio-ai/commit/74e91e937976ec7101992201c7cadde3b090ba62))
* [fix] let a declared frontmatter change defeat the body-hash dedup skip ([#246](https://github.com/noctua84/nescio-ai/issues/246)) ([9bd58c5](https://github.com/noctua84/nescio-ai/commit/9bd58c5e95b93c33e58832c258ae9d88bba42962))
* [fix] write MEMORY.md atomically via temp file and os.replace ([#266](https://github.com/noctua84/nescio-ai/issues/266)) ([c5eceaa](https://github.com/noctua84/nescio-ai/commit/c5eceaa36d9135760a05fc9f9920c3fdb7d62fae))
* builder verdicts lost in SubagentHandback messages ([#277](https://github.com/noctua84/nescio-ai/issues/277)) ([5212ee1](https://github.com/noctua84/nescio-ai/commit/5212ee12938f5d20986319a468840dfc3c5f089b))
* cap dream follow-ups and anchor the test-command regex ([#269](https://github.com/noctua84/nescio-ai/issues/269)) ([b79384c](https://github.com/noctua84/nescio-ai/commit/b79384cd5ee546af54136da860914b7c9e36c464))
* green the docs_site checks on main (stale catalog page, lifecycle pins) ([#284](https://github.com/noctua84/nescio-ai/issues/284)) ([8645b3f](https://github.com/noctua84/nescio-ai/commit/8645b3f92ad478ef115bd01686a947a1e98030da))
* make Claude review-learning capture work; tighten review workflow ([#259](https://github.com/noctua84/nescio-ai/issues/259)) ([3005423](https://github.com/noctua84/nescio-ai/commit/300542316387872ed7451a77b315584b9cc6a990))
* make every production write_text newline-safe, with a guard that works on Linux ([#267](https://github.com/noctua84/nescio-ai/issues/267)) ([1c45e66](https://github.com/noctua84/nescio-ai/commit/1c45e664bca0437db817b61a3bd77be49af51cd6))
* **memory:** give a frontmatter-only update its own ledger verb ([#264](https://github.com/noctua84/nescio-ai/issues/264)) ([ec32d30](https://github.com/noctua84/nescio-ai/commit/ec32d308bca56ac97d3e70dee0a8ad4930c2f26d))
* pass pr_number to the review core's Resolve PR context step via env ([#261](https://github.com/noctua84/nescio-ai/issues/261)) ([a7af7cd](https://github.com/noctua84/nescio-ai/commit/a7af7cd633e1365098376cfa6463b42f79b3817b))
* prompt-audit fixes — identifier-only theming, resolved contradictions, prompt hygiene ([#249](https://github.com/noctua84/nescio-ai/issues/249)) ([18c1433](https://github.com/noctua84/nescio-ai/commit/18c14339a3961eb70ce283896da767ebc7d0697d))
* review Claude Code session PRs in the automatic snippet ([#274](https://github.com/noctua84/nescio-ai/issues/274)) ([2c71129](https://github.com/noctua84/nescio-ai/commit/2c71129b08dff2bb73cd2335b8942ebe0c655e77))
* run the review core's Claude step in a read-only job ([#276](https://github.com/noctua84/nescio-ai/issues/276)) ([31bb44b](https://github.com/noctua84/nescio-ai/commit/31bb44b6fa7d44328ee690173a7e72eeaa16ec02))
* **site:** bring docs site back in sync with agents/ and hooks/ ([#288](https://github.com/noctua84/nescio-ai/issues/288)) ([6e8ca96](https://github.com/noctua84/nescio-ai/commit/6e8ca96fcdfe70f4298148758e79d977d7d84ce5))
* take GitHub write tools away from Claude and make the merge gate trust only its own verdict ([#263](https://github.com/noctua84/nescio-ai/issues/263)) ([e033109](https://github.com/noctua84/nescio-ai/commit/e033109b8fe8af2fc64884a6b539366f8e846084))


### Documentation

* [docs] case study on hardening the Claude review pipeline ([#270](https://github.com/noctua84/nescio-ai/issues/270)) ([5992c67](https://github.com/noctua84/nescio-ai/commit/5992c6747db0bfe902dfbd0bbc1ade425863be3d))
* [docs] remove a private organisation name from a discovery brief ([#271](https://github.com/noctua84/nescio-ai/issues/271)) ([f0c3f2f](https://github.com/noctua84/nescio-ai/commit/f0c3f2fcace456f8d9f4a1f425ce587ca462c458))
* [docs] stop prescribing a Refs footer as a non-closing reference ([#244](https://github.com/noctua84/nescio-ai/issues/244)) ([fee9fc0](https://github.com/noctua84/nescio-ai/commit/fee9fc0097e410a9759009a2db64f1857863ced7))
* [impl] tell the orchestrator not to guess a spawned task's model ([#280](https://github.com/noctua84/nescio-ai/issues/280)) ([031b6be](https://github.com/noctua84/nescio-ai/commit/031b6be0e169e7dfea998cae7e2ca1e9e67fb678))
* [impl] tell the orchestrator to name a model for general-purpose agents ([#291](https://github.com/noctua84/nescio-ai/issues/291)) ([05c30fd](https://github.com/noctua84/nescio-ai/commit/05c30fd8c4345e0eb796a6bf64b6301808020180))
* **case-studies:** agent evaluation and optimization material ([#272](https://github.com/noctua84/nescio-ai/issues/272)) ([81458c9](https://github.com/noctua84/nescio-ai/commit/81458c91027bd577d4882511490db9cc574e5451))
* plugin packaging design spike and crew/brain split evaluation ([#252](https://github.com/noctua84/nescio-ai/issues/252)) ([32618da](https://github.com/noctua84/nescio-ai/commit/32618dafc2c19b3323a30b0567746aa8c2afa205))
* refusal-transfer eval design spec, updated to the 5.5 crew ([#273](https://github.com/noctua84/nescio-ai/issues/273)) ([cd7ca50](https://github.com/noctua84/nescio-ai/commit/cd7ca5010b237d4b730fc67beef1f4a0c0c548c4))

## [1.11.0](https://github.com/noctua84/nescio-ai/compare/v1.10.0...v1.11.0) (2026-11-11)


### Features

* refuse a learning promotion into a non-brain repository ([#234](https://github.com/noctua84/nescio-ai/issues/234)) ([a56ebb7](https://github.com/noctua84/nescio-ai/commit/a56ebb7a57737ce21c3fed2265d454f097b556f3))


### Bug Fixes

* [fix] builders own the tests they turn red; orchestrator checks the base and confirms pins ([#241](https://github.com/noctua84/nescio-ai/issues/241)) ([6b202c7](https://github.com/noctua84/nescio-ai/commit/6b202c7378c4867e32ee67534b83c8d3fbdd79a8))
* [fix] emit YAML-safe frontmatter from the promote write path ([#230](https://github.com/noctua84/nescio-ai/issues/230)) ([ae5213e](https://github.com/noctua84/nescio-ai/commit/ae5213edb42f3f405f4fab6c990cedfacc252dcc))
* [fix] exclude docs/reports from the module gate, and repair memory's pattern ([#238](https://github.com/noctua84/nescio-ai/issues/238)) ([065da5c](https://github.com/noctua84/nescio-ai/commit/065da5c6766535482e5ca88b588239372f45b8b9))
* [fix] forbid destructive shell commands in read-only agents ([#240](https://github.com/noctua84/nescio-ai/issues/240)) ([ca908c4](https://github.com/noctua84/nescio-ai/commit/ca908c4577ac4cc92609fce5b20f1ec425a73fda))
* [fix] move the module-gate exclude assertions out of tests/ ([#239](https://github.com/noctua84/nescio-ai/issues/239)) ([b72d11a](https://github.com/noctua84/nescio-ai/commit/b72d11ae47e6f1268467fb11c729f15a319b3391))
* replace a managed frontmatter key with its whole value ([#231](https://github.com/noctua84/nescio-ai/issues/231)) ([d9e223b](https://github.com/noctua84/nescio-ai/commit/d9e223bdcbb8bc4b13f4bbdc4f827a8da7eff834))


### Documentation

* [docs] make running /harvest-memory in the brain an explicit precondition ([#233](https://github.com/noctua84/nescio-ai/issues/233)) ([f08e24d](https://github.com/noctua84/nescio-ai/commit/f08e24de77740d06147b8cd7674f684a8ca590e9))
* [docs] stop naming the installed brain's repository in published ADRs ([#236](https://github.com/noctua84/nescio-ai/issues/236)) ([6384eda](https://github.com/noctua84/nescio-ai/commit/6384eda8b3c7da5a5ec84c706c23f25592852cf6))

## [1.10.0](https://github.com/noctua84/nescio-ai/compare/v1.9.1...v1.10.0) (2026-11-02)


### Features

* move crew to 5.5 models and fix charter contradictions ([#222](https://github.com/noctua84/nescio-ai/issues/222)) ([8b766bb](https://github.com/noctua84/nescio-ai/commit/8b766bb04dbdcc10669b5ab51cb5cdbc98398950))
* surface a fired ADR 0002 memory trigger at SessionStart ([#216](https://github.com/noctua84/nescio-ai/issues/216)) ([a678e95](https://github.com/noctua84/nescio-ai/commit/a678e951386cb70e462304f4d364ae35b099f8ae))


### Bug Fixes

* [fix] move module-gate workflow tests out of the downstream-shipped tests/ ([#223](https://github.com/noctua84/nescio-ai/issues/223)) ([6080c57](https://github.com/noctua84/nescio-ai/commit/6080c575df4f8661f9b333c92da809c13a27663c))
* [test] patch record_stop by bare name so the fault is actually injected ([#227](https://github.com/noctua84/nescio-ai/issues/227)) ([003d94e](https://github.com/noctua84/nescio-ai/commit/003d94ed69d0d71e971ed31fa404c1b126c9a70c))


### Documentation

* [docs] forbid bare issue references in commit messages and PR bodies ([#224](https://github.com/noctua84/nescio-ai/issues/224)) ([bab92e4](https://github.com/noctua84/nescio-ai/commit/bab92e4b268f72de243c9cdf6087f9c955be6caa))
* [docs] point ADR 0005 Decision 7 at the issues that discharge it ([#218](https://github.com/noctua84/nescio-ai/issues/218)) ([822feb8](https://github.com/noctua84/nescio-ai/commit/822feb84b53d4fb8830569ac2bd3bd027bb052ef)), closes [#160](https://github.com/noctua84/nescio-ai/issues/160)
* [fix] correct crew count and learning-loop diagram ([#219](https://github.com/noctua84/nescio-ai/issues/219)) ([3c3ca4e](https://github.com/noctua84/nescio-ai/commit/3c3ca4e799a223016fa869c7567d7926b364829e))
* ADR 0005 Decision 7 -- nescio-ai is attended and the service is not ([#213](https://github.com/noctua84/nescio-ai/issues/213)) ([a346f56](https://github.com/noctua84/nescio-ai/commit/a346f56a6a49cd9fbd3599c7c3b5a92fbe8d84a2))
* **site:** add Commands, Hooks, Lifecycle pages and philosopher-theme table ([#221](https://github.com/noctua84/nescio-ai/issues/221)) ([9f88a51](https://github.com/noctua84/nescio-ai/commit/9f88a5116e618ba32499f93d7d7680c7583fe799))

## [1.9.1](https://github.com/noctua84/nescio-ai/compare/v1.9.0...v1.9.1) (2026-10-25)


### Bug Fixes

* resolve open CodeQL alerts (secret echo in scrub_check, workflow permissions) ([#214](https://github.com/noctua84/nescio-ai/issues/214)) ([f4023a4](https://github.com/noctua84/nescio-ai/commit/f4023a45c46f7a3fe51fcfe59a24c07a7a77af86))

## [1.9.0](https://github.com/noctua84/nescio-ai/compare/v1.8.1...v1.9.0) (2026-10-23)


### Features

* [impl] add session_anatomy.py context-anatomy report ([#182](https://github.com/noctua84/nescio-ai/issues/182)) ([8fd6423](https://github.com/noctua84/nescio-ai/commit/8fd642335c27167b867f580a84fe0904f3f46000))
* [impl] explicit tool allowlists and omitClaudeMd per agent ([#187](https://github.com/noctua84/nescio-ai/issues/187)) ([cb28ddd](https://github.com/noctua84/nescio-ai/commit/cb28ddd7338a8eee3eaf100e4b158f1a3fb4b781))
* [impl] let planner delegate research to explore and librarian ([#187](https://github.com/noctua84/nescio-ai/issues/187)) ([e99b441](https://github.com/noctua84/nescio-ai/commit/e99b441c01bede52db4cb9b0d42c119d69a7e54f))
* [impl] the units ingest path with supersession (stage 1b of [#180](https://github.com/noctua84/nescio-ai/issues/180)) ([bc3f7c3](https://github.com/noctua84/nescio-ai/commit/bc3f7c3ca9965e0caa64df5889fcb91768e3d47b))
* [impl] the units ingest path with supersession (stage 1b of [#180](https://github.com/noctua84/nescio-ai/issues/180)) ([6f24eef](https://github.com/noctua84/nescio-ai/commit/6f24eef72684f10c167090e69720b1d4a43b529d))
* [impl] weighted decomposition of subagent input in session_anatomy ([ec8efb1](https://github.com/noctua84/nescio-ai/commit/ec8efb178ca1bebd24274c206b1cd39582625501)), closes [#185](https://github.com/noctua84/nescio-ai/issues/185)
* add --by-agent-type memory-usage breakdown to check_memory_triggers ([#212](https://github.com/noctua84/nescio-ai/issues/212)) ([085308d](https://github.com/noctua84/nescio-ai/commit/085308d602ca76aa3f53af860e397b712e510412))
* add session_anatomy.py context-anatomy report ([1da01c6](https://github.com/noctua84/nescio-ai/commit/1da01c639127c2f4f9e7d6b7668527abcd6ae5e7))
* explicit per-agent tool allowlists and omitClaudeMd ([a4a4496](https://github.com/noctua84/nescio-ai/commit/a4a44967ffe30770e76392ea9b261319dd9b087a))
* repo registry + trail-key alias — one repo, one memory dir ([06f13f1](https://github.com/noctua84/nescio-ai/commit/06f13f152807eef4b82f78667fdf3944415eb93c))
* repo registry + trail-key alias — one repo, one memory dir ([f6646d6](https://github.com/noctua84/nescio-ai/commit/f6646d6d9a80180d52fa5af58ca982c8944d2c66)), closes [#195](https://github.com/noctua84/nescio-ai/issues/195)
* weighted decomposition of subagent input in session_anatomy ([f907bda](https://github.com/noctua84/nescio-ai/commit/f907bdaeaea15beb22d3f62f310773941ed7cc32))


### Bug Fixes

* [fix] adopt MarkerBlock in promote_learnings.py (stage 1a of [#180](https://github.com/noctua84/nescio-ai/issues/180)) ([a84e1c3](https://github.com/noctua84/nescio-ai/commit/a84e1c3a3c317de66f1aa38f94738cb4b52fd067))
* [fix] keep parenthesised tool entries whole in the agent catalog ([#187](https://github.com/noctua84/nescio-ai/issues/187)) ([6e8fa82](https://github.com/noctua84/nescio-ai/commit/6e8fa8200073c2313557aede7b00f37949526c04))
* [fix] measure module_gate hits from --head, not the working tree ([2bd1e1a](https://github.com/noctua84/nescio-ai/commit/2bd1e1a205ae4fc60753abf545c14335c3fa6e9c))
* [fix] refuse a body-shaped nomination against an anchored units block ([0e03fc6](https://github.com/noctua84/nescio-ai/commit/0e03fc6a4113d97646bfe2a1030d22e0e9be5fdf))
* [fix] restore the lost line continuation in the exclude list ([39d9d76](https://github.com/noctua84/nescio-ai/commit/39d9d764a4b2af33b625e348eb9570309d652bb2))
* [fix] skip redirect targets and count only repeated reads in session_anatomy ([#182](https://github.com/noctua84/nescio-ai/issues/182)) ([2c3a256](https://github.com/noctua84/nescio-ai/commit/2c3a256ee4952027d5269ccb98362b1ddf97c40c))
* [fix] tighten hot-file path extraction in session_anatomy ([#182](https://github.com/noctua84/nescio-ai/issues/182)) ([468d72f](https://github.com/noctua84/nescio-ai/commit/468d72fae89d6ecba1f7f58fe9b4d2edd3acec39))
* adopt MarkerBlock in promote_learnings.py (stage 1a of [#180](https://github.com/noctua84/nescio-ai/issues/180)) ([d72376a](https://github.com/noctua84/nescio-ai/commit/d72376a5d344b2f6f2036bfede4942a7830d4b7f))
* **agents:** cite brain memory by a path that resolves outside the brain repo ([#211](https://github.com/noctua84/nescio-ai/issues/211)) ([4a83396](https://github.com/noctua84/nescio-ai/commit/4a83396575fff991f0b13609789d33fcf54856ad))
* measure module_gate hits from --head, not the working tree ([2a4c132](https://github.com/noctua84/nescio-ai/commit/2a4c132115f51856a1ad5a815254d876fd5b01cf))
* refuse a body-shaped nomination against an anchored units block ([#208](https://github.com/noctua84/nescio-ai/issues/208)) ([e610cdd](https://github.com/noctua84/nescio-ai/commit/e610cddfb701b42a5b1592c4667eed8999451149))
* scrub_check resolves custom terms from the repo root and scans file arguments ([f478c0e](https://github.com/noctua84/nescio-ai/commit/f478c0e149af6bf86fc6e7cce0b5288dbb19ea2c))
* scrub_check resolves custom terms from the repo root and scans file arguments ([95bf080](https://github.com/noctua84/nescio-ai/commit/95bf080fc4faf1de0be1ec87e7b6a4a0a249776d)), closes [#196](https://github.com/noctua84/nescio-ai/issues/196)


### Documentation

* [docs] amend ADR 0005 Consequence 4 -- the guarantee is no enumeration ([ac134d3](https://github.com/noctua84/nescio-ai/commit/ac134d337127d971953d9fed65185645a0580d7b))
* [docs] amend ADR 0007 Decision 2 -- supersession, not union-merge ([f585837](https://github.com/noctua84/nescio-ai/commit/f585837065035491c5a929ca22366581508d3cf1))
* [docs] correct ADR 0007's authorship split -- it had the ratio backwards ([a0cd759](https://github.com/noctua84/nescio-ai/commit/a0cd75966f6165d4d8435894a89311ba03d84f40))
* [docs] put static analysis on the roadmap, via the rule that already exists ([500e9f0](https://github.com/noctua84/nescio-ai/commit/500e9f09e93af41e7aeac7608e08556ecc2d98bd))
* [docs] reconcile the roadmap with the Parked triage ([d3a6282](https://github.com/noctua84/nescio-ai/commit/d3a6282e79e57cc82f8811fc47af4ee9b7633c9c))
* amend ADR 0005 Consequence 4 -- the guarantee is no enumeration, not no read-back ([000f9df](https://github.com/noctua84/nescio-ai/commit/000f9df59b0b46ee3b7fa8301982a446bc271329))
* amend ADR 0007 Decision 2 -- supersession, not union-merge ([cf78737](https://github.com/noctua84/nescio-ai/commit/cf78737abc96e988d74668c3e40953bfb01a9690))
* correct ADR 0007's authorship split -- it had the ratio backwards ([331e496](https://github.com/noctua84/nescio-ai/commit/331e496555633443b5e550f8b4a34080bd407eba))
* create-adr points at memory/repo/&lt;dir&gt;/adr/ generically ([6f288cc](https://github.com/noctua84/nescio-ai/commit/6f288cc26aed498222d3ca9cfc62349a42e5f4f9))
* create-adr points at memory/repo/&lt;dir&gt;/adr/ generically ([21d16c6](https://github.com/noctua84/nescio-ai/commit/21d16c68c4a1f6d5576f13a860f917167f15add7)), closes [#197](https://github.com/noctua84/nescio-ai/issues/197)
* put static analysis on the roadmap, via the rule that already exists ([708d6c8](https://github.com/noctua84/nescio-ai/commit/708d6c892a830c7d4414b1eeb79e8190f6c0639f))
* reconcile the roadmap with the Parked triage ([c205c03](https://github.com/noctua84/nescio-ai/commit/c205c03f9f142988c27ad5104327c0f0d62b6d50))

## [1.8.1](https://github.com/noctua84/nescio-ai/compare/v1.8.0...v1.8.1) (2026-10-04)


### Documentation

* [docs] ADR 0007 -- the ingest seam is the nomination, not the note ([428f73f](https://github.com/noctua84/nescio-ai/commit/428f73f52682b05aff72dd7fef34249147021572))
* [docs] point ADR 0007 Decision 2 at its work order ([94b7664](https://github.com/noctua84/nescio-ai/commit/94b76641a1483896b79317be4587926f1654a4a8))
* ADR 0007 -- the ingest seam is the nomination, not the note ([0349937](https://github.com/noctua84/nescio-ai/commit/034993753713726e7a115fdabc965e1e2b8dd0c2))
* withdraw ADR 0005 Decision 3, retrieval returns passages not whole notes ([e41dedb](https://github.com/noctua84/nescio-ai/commit/e41dedbdf419cc0eef3877261451569d79fe91af))

## [1.8.0](https://github.com/noctua84/nescio-ai/compare/v1.7.1...v1.8.0) (2026-10-03)


### Features

* [impl] let a harvest declare a learning it could not route ([5c389ad](https://github.com/noctua84/nescio-ai/commit/5c389ad07265d6a5a9d5b016b4aa159a2a1791d3)), closes [#168](https://github.com/noctua84/nescio-ai/issues/168)
* [impl] report ADR 0002's four memory revisit triggers ([a7607d8](https://github.com/noctua84/nescio-ai/commit/a7607d8bfa0afb63d230543e347810a0ca430f93)), closes [#168](https://github.com/noctua84/nescio-ai/issues/168)
* gate unacknowledged growth of oversized files in CI ([2bf5938](https://github.com/noctua84/nescio-ai/commit/2bf5938d2a43770b01ed33595f98b1159e55909b))
* instrument ADR 0002's four memory revisit triggers ([870b46f](https://github.com/noctua84/nescio-ai/commit/870b46f0ecb1fbec3e6603bc84c3e15f3a12fa56))


### Bug Fixes

* **agents:** quote description scalars so five agents load; guard frontmatter with strict YAML ([9e3897c](https://github.com/noctua84/nescio-ai/commit/9e3897c9b4f66bd28d7c6711ff2b912080906751))


### Documentation

* **adr:** amend ADR 0005 with the trigger figures its instrumentation produced ([92f9963](https://github.com/noctua84/nescio-ai/commit/92f9963f28fea6a4812a6a0d129abe79921381a8))
* **adr:** amend ADR 0005 with the trigger figures its instrumentation produced ([eb9b116](https://github.com/noctua84/nescio-ai/commit/eb9b11647ef79aa7e44b6a46bc198330fe95658c))
* **adr:** record that lint suppressions are documentation ([8dd6164](https://github.com/noctua84/nescio-ai/commit/8dd6164ba15b0ac7dee3fd9a6f52b24e94a21798))
* **adr:** record that lint suppressions are documentation (ADR 0006) ([c95941f](https://github.com/noctua84/nescio-ai/commit/c95941fae7072a64f0f9264dc090de7492d88d40))

## [1.7.1](https://github.com/noctua84/nescio-ai/compare/v1.7.0...v1.7.1) (2026-10-02)


### Documentation

* **adr:** adopt semantic retrieval as a service; supersede ADR 0002 ([86dfe88](https://github.com/noctua84/nescio-ai/commit/86dfe8894f105418ceef9b77a0b3f7a67bc82740))
* **adr:** adopt semantic retrieval as a service; supersede ADR 0002 ([7872ee6](https://github.com/noctua84/nescio-ai/commit/7872ee6cf9062197bb08fb38ea9d56cc3997550b))
* **adr:** land ADR 0004 and the [#70](https://github.com/noctua84/nescio-ai/issues/70) plan, with their calibration marked stale ([bb8afa0](https://github.com/noctua84/nescio-ai/commit/bb8afa04f1105685f35c017a317703d6d1b99738))
* **roadmap:** move the shipped learning-log retention out of the planned list ([bd1a9de](https://github.com/noctua84/nescio-ai/commit/bd1a9de6ce0a09a69327f843613f3d9213254545))
* **roadmap:** move the shipped learning-log retention out of the planned list ([7f99a2c](https://github.com/noctua84/nescio-ai/commit/7f99a2cd6d32a61fdfb178158c36fe079ab82157))

## [1.7.0](https://github.com/noctua84/nescio-ai/compare/v1.6.0...v1.7.0) (2026-09-25)


### Features

* **adr:** upstream the ADR publishing pipeline ([48f6ba3](https://github.com/noctua84/nescio-ai/commit/48f6ba3523e5f8e7dffb4e62a379af15dec29365))
* **adr:** upstream the ADR publishing pipeline ([0bd09ab](https://github.com/noctua84/nescio-ai/commit/0bd09abd631fe52cb4a37cea376ecd190d6725b4))
* **sync:** gate deletions behind an explicit opt-in in --apply ([63af6da](https://github.com/noctua84/nescio-ai/commit/63af6dadfa7721bff8f7d0cbda514004221e0ecd))
* **sync:** gate deletions behind an explicit opt-in in --apply ([774d6d4](https://github.com/noctua84/nescio-ai/commit/774d6d45e35bb270f279f61184f8f4ea15627dd6)), closes [#138](https://github.com/noctua84/nescio-ai/issues/138)
* **sync:** never delete what the instance's own .gitignore excludes ([d1991cf](https://github.com/noctua84/nescio-ai/commit/d1991cfc0fc995f507cf223464e41a89b73da1e0))


### Bug Fixes

* [fix] harden --check for native command strings; pin venv-candidate filters ([#144](https://github.com/noctua84/nescio-ai/issues/144)) ([c577e45](https://github.com/noctua84/nescio-ai/commit/c577e45ca7e46d6dc3bf4a6f939cf2d4615ef1f7))
* [impl] never wire hooks to a virtualenv interpreter; add --check ([#144](https://github.com/noctua84/nescio-ai/issues/144)) ([b46483c](https://github.com/noctua84/nescio-ai/commit/b46483cb5fd8f2ebea0430fecb49d65c8d399001))
* **agents:** stop builder tier routing from failing open to Opus ([c9ae7f9](https://github.com/noctua84/nescio-ai/commit/c9ae7f9db23fe8cda4943f1f45be1201512f8f7e))
* **agents:** stop builder tier routing from failing open to Opus ([cd20561](https://github.com/noctua84/nescio-ai/commit/cd20561171bc40962d5897a2155b620590020c3d))
* **harvest:** close the four defects that would corrupt a large harvest run ([43dc7bf](https://github.com/noctua84/nescio-ai/commit/43dc7bf8b2e66222c7193fcfdb20c910a857955e))
* **harvest:** close the four defects that would corrupt a large harvest run ([b6f51f0](https://github.com/noctua84/nescio-ai/commit/b6f51f0c73540197c09a2ee39499d612de7a2435)), closes [#53](https://github.com/noctua84/nescio-ai/issues/53)
* **harvest:** key the nudge and pending marker on the repo, not the worktree ([264f529](https://github.com/noctua84/nescio-ai/commit/264f529ac7e16f78460a9cc031c411831728964b))
* **harvest:** key the nudge and pending marker on the repo, not the worktree ([d12a721](https://github.com/noctua84/nescio-ai/commit/d12a721f885be298e2830d3a2091a909190bb609))
* **harvest:** stamp the watermark after delivery, not before ([dbab707](https://github.com/noctua84/nescio-ai/commit/dbab707bbe0acc66d95145aa1664c39f36e5f67b))
* **harvest:** stamp the watermark after delivery, not before ([753935e](https://github.com/noctua84/nescio-ai/commit/753935efd10b473677e70859934a8f8026543588))
* **install:** never wire hooks to a virtualenv interpreter; add --check ([f797d7b](https://github.com/noctua84/nescio-ai/commit/f797d7bc21db2d4b1d72fa814df0f1b38f84baad))
* **scrub:** guard stdout and stderr so a warning cannot mask a secret finding ([7c20069](https://github.com/noctua84/nescio-ai/commit/7c20069cdd9ea02f33a1da02fbbd3f74d0d5b9e7))
* **scrub:** guard stdout and stderr so a warning cannot mask a secret finding ([591f5b4](https://github.com/noctua84/nescio-ai/commit/591f5b49404d524d26f9663813619fbc12ea3f16))


### Performance Improvements

* **orchestrator:** carry a Discovery Brief into every subagent dispatch ([a2796ff](https://github.com/noctua84/nescio-ai/commit/a2796ff47fdf2710e289b5a532bd850002af5788))
* **orchestrator:** carry a Discovery Brief into every subagent dispatch ([d2dc99c](https://github.com/noctua84/nescio-ai/commit/d2dc99c33163cbb95b400cbba3ba4e385f6ca20c))


### Documentation

* **agents:** record model precedence; accept a [1m] context-window suffix ([814cae7](https://github.com/noctua84/nescio-ai/commit/814cae7385ad196d9dcbb06bc2a0deaca52614b3))
* **agents:** record model precedence; accept a [1m] context-window suffix ([e079706](https://github.com/noctua84/nescio-ai/commit/e079706e924c28577ec002bdc3eebab61059586b))
* **agents:** scope the model-precedence claim to the CLI surface ([f047eca](https://github.com/noctua84/nescio-ai/commit/f047ecaeb6ec65f985c503bd7004dd28ec51f376))

## [1.6.0](https://github.com/noctua84/nescio-ai/compare/v1.5.1...v1.6.0) (2026-09-10)


### Features

* [impl] add layered-api-design skill, gated on project declaration ([b38b27e](https://github.com/noctua84/nescio-ai/commit/b38b27e2d2789d3e77bfbc00f084dbe502800238))
* [impl] add modular-design skill ([4773882](https://github.com/noctua84/nescio-ai/commit/4773882473de02827205f6f6ed4c2c14602676d8))
* [impl] add module_scan, a read-only file-size tripwire report ([e5cf9c9](https://github.com/noctua84/nescio-ai/commit/e5cf9c96e3c4f0f041f0ff9b53531eab8ddeaeed))
* [impl] add summary and provenance keywords to render_diff ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([91a1e9f](https://github.com/noctua84/nescio-ai/commit/91a1e9f153c0ec51c7efb32d38463559300149af))
* [impl] make the overlay sync theme-aware by materialising upstream ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([3b274fd](https://github.com/noctua84/nescio-ai/commit/3b274fdc2c580f61f818f6e5d50c82554b5ec433))
* [impl] teach the crew module boundaries at write and review time ([eb46141](https://github.com/noctua84/nescio-ai/commit/eb461413b366d5b9c9c5a7c576cbbdc233f6b1c4))
* modular design doctrine — cohesion tripwire, split procedure, opt-in layering ([1760340](https://github.com/noctua84/nescio-ai/commit/17603407d750cfe70d4589fcb726eb54ed26957b))


### Bug Fixes

* [fix] align layered-api-design's review checklist with its anti-patterns ([95a3230](https://github.com/noctua84/nescio-ai/commit/95a323089361f01ec96efa9b7ecf992074ab91cd))
* [fix] capture stdout in module_scan tests and survive a missing git ([61b7107](https://github.com/noctua84/nescio-ai/commit/61b7107fd31ef40b6cc3ae99ea91f776fa6d3c6d))
* [fix] correct format_report's false-clean on --top and validate its arguments ([c5bce17](https://github.com/noctua84/nescio-ai/commit/c5bce176a98b6b57e64672687d2f0a06dea636f8))
* [fix] correct the greppable/readable tell count in layered-api-design ([354a5bb](https://github.com/noctua84/nescio-ai/commit/354a5bbfc9140dab4a99d17898f16aaa0fdcf689))
* [fix] make the module tripwire actually fire, and close the charter/skill seams ([dc7fc34](https://github.com/noctua84/nescio-ai/commit/dc7fc34e6633cc0d3902d5b6d8f3cca6551fdd9c))
* [fix] resync the plan with the shipped branch and close the module-verdict seam ([69a8dbd](https://github.com/noctua84/nescio-ai/commit/69a8dbd0ad22442aeb609f2dbe4ef39c4b1fa8ac))
* [fix] stop CLAUDE.md's architecture section from reading as a live declaration ([259c5a0](https://github.com/noctua84/nescio-ai/commit/259c5a05188ff70beeb9001a432bf031962d3047))
* [fix] warn about a desynced crew before classifying the theme ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([5d4c825](https://github.com/noctua84/nescio-ai/commit/5d4c8252131c53ebde4426db024027092b9e8171))
* **sync:** [fix] desynced_agents skips entries it cannot read as a charter ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([ef202ac](https://github.com/noctua84/nescio-ai/commit/ef202ac2709de5650707dc359fa779355f2c0ccc))
* **sync:** [fix] frame an exception raised by the renderer before re-raising ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([42742da](https://github.com/noctua84/nescio-ai/commit/42742da5213ff2893d4c67564e7ab742344ac9a1))
* **sync:** [fix] refuse a themed dest that has lost its theme representative ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([48fb692](https://github.com/noctua84/nescio-ai/commit/48fb692506137d14076479cc67b00577b337057b))
* **sync:** [fix] tell the truth about a charter dest's roster cannot express ([#133](https://github.com/noctua84/nescio-ai/issues/133), [#142](https://github.com/noctua84/nescio-ai/issues/142)) ([6147b56](https://github.com/noctua84/nescio-ai/commit/6147b56ff8e6f1628bf699cf515d85951ece2748))
* **sync:** make the overlay sync theme-aware by materialising a themed upstream ([81a0351](https://github.com/noctua84/nescio-ai/commit/81a0351f956de6ddf6ad632b36447995f0bcde7b))
* **sync:** warn when the sync script replaces itself mid-run ([aa0c1b5](https://github.com/noctua84/nescio-ai/commit/aa0c1b58da4fb0de6fa5b4b648b449124cdc892a))
* **theme:** [fix] _frontmatter_block reports broken charters, not just missing ones ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([a456f65](https://github.com/noctua84/nescio-ai/commit/a456f65c5ca38f7b32dfc47009f7fea83d5bc572))
* **theme:** [fix] run the residue check after every non-dry-run pass ([58030b6](https://github.com/noctua84/nescio-ai/commit/58030b60fcc631652a1ea73106367743fc930421)), closes [#137](https://github.com/noctua84/nescio-ai/issues/137)
* **theme:** [fix] treat a frontmatter-less agents/*.md as documentation, not a desynced charter ([a935f97](https://github.com/noctua84/nescio-ai/commit/a935f975bc5770c09c9e1fa8f46d4e2b09f24c5b))


### Documentation

* [chore] amend plan for the desync-ordering hole ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([fd3e881](https://github.com/noctua84/nescio-ai/commit/fd3e88166651eb0fc787e933d742d065b58d675d))
* [chore] file the QA audit report for the theme-aware sync ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([44627a0](https://github.com/noctua84/nescio-ai/commit/44627a0a9339e869ad84a41dfd20d80ab56c236b))
* [chore] plan theme-aware overlay sync ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([ba7c015](https://github.com/noctua84/nescio-ai/commit/ba7c0156a249013e3cd083027f14094621602599))
* [chore] re-date the plan after merging main ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([a3433b1](https://github.com/noctua84/nescio-ai/commit/a3433b1e2f8aba1aa9ff6bd12de1ffdfdbe629a9))
* [docs] add modular design doctrine implementation plan ([f8e02a5](https://github.com/noctua84/nescio-ai/commit/f8e02a55d00a8234c0d7d1bb4204dbc438cc498c))
* [docs] add modular design doctrine spec ([c3ed3f1](https://github.com/noctua84/nescio-ai/commit/c3ed3f1eff4ecef2ba17ca2c7f3e355f9d3f71db))
* [docs] describe the theme-aware sync in the README ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([7a8a48a](https://github.com/noctua84/nescio-ai/commit/7a8a48a18bdc6b2bf3c5165c98748355b9796928))
* [docs] document the architecture declaration and the two new skills ([58cce3a](https://github.com/noctua84/nescio-ai/commit/58cce3a473a2d804f5af5eb24e9e09250224ebf6))
* [docs] fix a vacuous verification step in the modular design plan ([38f0457](https://github.com/noctua84/nescio-ai/commit/38f0457ee42f89ad825f5f38f6371d0eb9fcfc16))
* [docs] record the theme-aware overlay sync in ROADMAP ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([fbc6452](https://github.com/noctua84/nescio-ai/commit/fbc64524233436f419e24299705495a959bf28d5))
* [docs] record why the refactor commit bracket doubles ([02d5a5e](https://github.com/noctua84/nescio-ai/commit/02d5a5ec069197e738231f03243450ad9e9962cb))
* [docs] restore the theme anchor link and de-timestamp the README bullet ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([0400e31](https://github.com/noctua84/nescio-ai/commit/0400e3138feace30044cdb9d43ec7b75cc488e0f))
* [docs] reword the ROADMAP sync bullet ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([68d6514](https://github.com/noctua84/nescio-ai/commit/68d6514a17d5b7b54d939a3336a799361f110e88))
* make work placement a phase-independent orchestrator rule ([0a96db2](https://github.com/noctua84/nescio-ai/commit/0a96db2139bf9bbae6ade4775233828a43d7f28b))
* **sync:** [fix] escape the regex backslashes in the R8 docstring paragraph ([#133](https://github.com/noctua84/nescio-ai/issues/133)) ([83358a2](https://github.com/noctua84/nescio-ai/commit/83358a2f0ab1c41a372059508b15bae6a2644d76))

## [1.5.1](https://github.com/noctua84/nescio-ai/compare/v1.5.0...v1.5.1) (2026-09-09)


### Bug Fixes

* **sync:** give a downstream instance a test suite it can actually run ([6566dbd](https://github.com/noctua84/nescio-ai/commit/6566dbd6c6ef7b598e8079fecaab57ed1bde6c9b))
* **sync:** give a downstream instance a test suite it can actually run ([1ba217e](https://github.com/noctua84/nescio-ai/commit/1ba217e774c484662d1f3cc61391b5420e23a1da)), closes [#128](https://github.com/noctua84/nescio-ai/issues/128)

## [1.5.0](https://github.com/noctua84/nescio-ai/compare/v1.4.0...v1.5.0) (2026-09-04)


### Features

* **crew:** bound qa-guard's write scope and audit it by diff ([2bf6b6d](https://github.com/noctua84/nescio-ai/commit/2bf6b6d6fd470aa5600ae57b04189f697df1a789))
* **crew:** bound qa-guard's write scope and audit it by diff ([caaa3a0](https://github.com/noctua84/nescio-ai/commit/caaa3a079bf7dab18e3321431a1928e9ab42267a))
* **docs:** draw the full 17-agent roster in the crew diagram ([d923f62](https://github.com/noctua84/nescio-ai/commit/d923f62b4591b17160aaa39c19de4dc83486f936))
* **docs:** draw the full 17-agent roster in the crew diagram ([ec21441](https://github.com/noctua84/nescio-ai/commit/ec21441a81d769a98db4c1b2a5162736414ba139))
* **theme:** name the four new crew roles after philosophers ([c79dbac](https://github.com/noctua84/nescio-ai/commit/c79dbaca4850fe3f2743192769ab43b17fbd1ac3))


### Bug Fixes

* [impl] converge a desynced crew tree and pre-flight rename conflicts ([7c1fb80](https://github.com/noctua84/nescio-ai/commit/7c1fb801f342a66d3d28ea149bca6cebc8269f6c))
* [impl] declare the bounded writers' file boundary in their charters ([5f83dfd](https://github.com/noctua84/nescio-ai/commit/5f83dfde4f462729c5e87a79dc800610ebba2905))
* [impl] extract crew constants and fix theme tier corruption ([cfd7285](https://github.com/noctua84/nescio-ai/commit/cfd72851650667c1f5cc8c80dfdc00c482b34bc8))
* [impl] make the write-boundary doc-lint bite, and fix Edit detection ([3c657a0](https://github.com/noctua84/nescio-ai/commit/3c657a05ecddf166038959420f0956716bba580e))
* [impl] rewrite ALL-CAPS crew names when applying the theme ([1e0a5bd](https://github.com/noctua84/nescio-ai/commit/1e0a5bda10e11f6e6f89173c328243e5bab44cae))
* [test] pin the theme properties the round trip cannot see ([6eda19e](https://github.com/noctua84/nescio-ai/commit/6eda19e05ff064a1f7601f238acb3629c53a1d08))
* [test] rebuild the write-policy tests on the shared crew roster ([89e104b](https://github.com/noctua84/nescio-ai/commit/89e104bd0ba2f874729deeed3a5c6940340fa025))
* **agents:** correct the write-access claim in the builder charters ([36d04aa](https://github.com/noctua84/nescio-ai/commit/36d04aab84b9e02f8bb314ba802f205ae5bf902e))
* **agents:** correct the write-access claim in the builder charters ([a2f30bf](https://github.com/noctua84/nescio-ai/commit/a2f30bf1b441e25534866abeee23136cbe9c2486))
* **agents:** correct the writer count after qa-guard left CODE_WRITERS ([4b83487](https://github.com/noctua84/nescio-ai/commit/4b834875536d5b5b0f1792e42c4a79ce3170e771))
* correct README write-permission claim and guard vacuous tests ([63bc4fe](https://github.com/noctua84/nescio-ai/commit/63bc4fe496abe792bb5ae3f3ff54014ce0f16f47))
* **crew:** close the blind spots in the qa-guard CI gate audit ([eef18fa](https://github.com/noctua84/nescio-ai/commit/eef18faaadf8b7947b67e9eb4ff7ec4cc1b2356d))
* **crew:** derive the boundary match mode from the boundary's shape ([ac04470](https://github.com/noctua84/nescio-ai/commit/ac0447045c3d7e6cfe0856e4541b33e45686c6a9))
* **crew:** make the CI gate assertion count staged-aware ([95c1784](https://github.com/noctua84/nescio-ai/commit/95c1784201257e6fa4412cd6151eb2e66286c431))
* **crew:** teach the theme and the tests about the six new agents ([714ea43](https://github.com/noctua84/nescio-ai/commit/714ea4316deb908cc7da634757cd04d78c53b969))
* **docs:** stop gating merges on catalog drift; make the site self-heal ([e3a6bfe](https://github.com/noctua84/nescio-ai/commit/e3a6bfef613a97c95ed7b24df6909c3b45e7cbc5))
* **install:** make hook wiring matcher-aware ([bf5e50a](https://github.com/noctua84/nescio-ai/commit/bf5e50aeaee0c9127fa58657c2f7a4c881cddf1a))
* **install:** make hook wiring matcher-aware ([eb4c46e](https://github.com/noctua84/nescio-ai/commit/eb4c46e0539f1878726cbcbd4641e3d01de7cbb7))
* **readiness:** classify markers before splicing, and refuse when malformed ([ceebae1](https://github.com/noctua84/nescio-ai/commit/ceebae1f7e64e51c17c09378a888ed20329f37ff))
* **readiness:** classify markers before splicing, and refuse when malformed ([ecd9818](https://github.com/noctua84/nescio-ai/commit/ecd981878b297e99124a8f106e38a0e6ca17f917))
* **tests:** reject a revoked write-access declaration ([7cf1b89](https://github.com/noctua84/nescio-ai/commit/7cf1b89798c21bbfcf6f7b43154b4b2e9b8bbdc1))
* verify theme convergence and refuse an ambiguous tree ([3be082c](https://github.com/noctua84/nescio-ai/commit/3be082c447080eaa52ad521d3295194b765f413c))
* **wiki:** stop wiki_index destroying hand-written MEMORY.md content ([b203aa6](https://github.com/noctua84/nescio-ai/commit/b203aa644da8be0294b3a0c9115a61534d7a8743))


### Documentation

* **brand:** drop the crew count from the diagram caption ([fae6510](https://github.com/noctua84/nescio-ai/commit/fae65101ca1954a8ced778ea876bbf65dfabde7f))
* **brand:** re-measure the note-placement comment against the current layout ([d7cfc21](https://github.com/noctua84/nescio-ai/commit/d7cfc214969bb0d0583b101d199e6498c96a7c07))
* **catalog:** regenerate after qa-guard's charter gained a boundary line ([e7387bb](https://github.com/noctua84/nescio-ai/commit/e7387bb8456cdaaac062f3361a8cd91466213a28))
* **catalog:** regenerate agents.md from the pinned routing table ([1fdccd0](https://github.com/noctua84/nescio-ai/commit/1fdccd04f27bcc114008bcbed948f3e0de8e66e4))
* **catalog:** regenerate the agent catalog after [#90](https://github.com/noctua84/nescio-ai/issues/90) ([04bf479](https://github.com/noctua84/nescio-ai/commit/04bf4799448ada1e2561af7a8e4c044b5067c845))
* **ci:** correct the catalog-guard comment's history ([1c7c5c3](https://github.com/noctua84/nescio-ai/commit/1c7c5c33ba0c6de96314fe69d25cb8076eb065c0))
* **contributing:** catalog routing is a courtesy, not a merge gate ([a13460b](https://github.com/noctua84/nescio-ai/commit/a13460bbe83ef8ca2dd82f96a985a32546c3f69b))
* **contributing:** write down what registering an agent requires ([f3b64c3](https://github.com/noctua84/nescio-ai/commit/f3b64c3ab4566533767d6e82dfc25de53c724947))
* document the six new crew members in the README ([c99f24e](https://github.com/noctua84/nescio-ai/commit/c99f24e14188666fd0ab82e94a3d512fe7356e60))
* **plans:** record what was built, not what was proposed ([57b1c88](https://github.com/noctua84/nescio-ai/commit/57b1c885bac037479f529b9d908a91ade9736782))
* **plans:** track the docs-catalog single-roster plan ([5e41a38](https://github.com/noctua84/nescio-ai/commit/5e41a38bcb1d05029533e2ded4e39226300109d0))
* **plans:** track the philosopher-theme plan ([2bb2226](https://github.com/noctua84/nescio-ai/commit/2bb2226c65f641636ec3e65e2f62afea6da93f3f))
* warn about themed checkouts and fix the BuiltSiteTest count ([cab8079](https://github.com/noctua84/nescio-ai/commit/cab8079798a322da41a24c5fb953a7e25cd54c54))

## [1.4.0](https://github.com/noctua84/nescio-ai/compare/v1.3.1...v1.4.0) (2026-08-30)


### Features

* **docs:** fit the diagrams to the column and open them full size ([9ae3904](https://github.com/noctua84/nescio-ai/commit/9ae39043e80e047b62765f92ff263ea3655eb3c7))
* **docs:** fit the diagrams to the column and open them full size ([178c8a0](https://github.com/noctua84/nescio-ai/commit/178c8a006274dfe19f7fc4dbf5be008eaee3911e))
* **harvest:** add a promotion receipt and a stamp rollback tool ([1355202](https://github.com/noctua84/nescio-ai/commit/1355202d670f7b93c337bd36464185e7d2c3f4a0))
* **harvest:** declare the trails a harvest reads up front ([0e09886](https://github.com/noctua84/nescio-ai/commit/0e09886799377af8dd5518cbff4e790db1fe495b))
* **roadmap:** add the fetch layer and network reconciliation checks ([824126d](https://github.com/noctua84/nescio-ai/commit/824126db550a8d1e484e3ef0e704c5fb3c553f27))
* **roadmap:** automatic drift check against open issues and milestones ([#60](https://github.com/noctua84/nescio-ai/issues/60)) ([84f742a](https://github.com/noctua84/nescio-ai/commit/84f742a7b0a476998e3245d707556fe06b20cef3))
* **roadmap:** guard README's roadmap section against issue state ([6348d40](https://github.com/noctua84/nescio-ai/commit/6348d408ee8ead96813a110e465c90f4ea63e355))
* **scripts:** add the roadmap drift checker's parser, offline checks, and CLI ([f18e6d7](https://github.com/noctua84/nescio-ai/commit/f18e6d7b6d54e817c794d07afac475442384b6ab))


### Bug Fixes

* **brand:** rebalance the crew diagram's centre stack ([a180586](https://github.com/noctua84/nescio-ai/commit/a1805867013c5e479be31059e63fcbc9cf0f163d))
* **harvest:** stamp only the trails a harvest declared it read ([7bee607](https://github.com/noctua84/nescio-ai/commit/7bee607a2f3285e8100f88dd05e08055ba097b6b))
* **harvest:** stamp only the trails the harvest declared it read ([26a954d](https://github.com/noctua84/nescio-ai/commit/26a954d44e96d46ca5413dadb6598029ba4a23ee))
* **sync:** compare framework files as text, not bytes ([79efff9](https://github.com/noctua84/nescio-ai/commit/79efff9adebaeb0d63dd5a9c71f097960d8b3c48))
* **sync:** compare framework files as text, not bytes ([d52af12](https://github.com/noctua84/nescio-ai/commit/d52af128cd2aa14943aad43520193d8d36197d7b)), closes [#100](https://github.com/noctua84/nescio-ai/issues/100)


### Documentation

* **case-studies:** add orchestration failure-modes case study ([2beb76e](https://github.com/noctua84/nescio-ai/commit/2beb76e78c552d5d3b31143b4853435b7e1b1242))
* **case-studies:** name the mechanism behind the concurrency failure ([7a06e00](https://github.com/noctua84/nescio-ai/commit/7a06e000a29a7d76ba935f46ad34d4eee3aa0a70))
* **case-studies:** name the mechanism behind the concurrency failure ([9e4bbfd](https://github.com/noctua84/nescio-ai/commit/9e4bbfd186c9fe5167273ee42fab27cf4410e89f))
* **case-studies:** three scope decisions, all correct, none the same rule ([1614eea](https://github.com/noctua84/nescio-ai/commit/1614eea7e70b32aca6230d0782d6fc389e54baea))
* **case-studies:** three scope decisions, all correct, none the same rule ([b6f2e21](https://github.com/noctua84/nescio-ai/commit/b6f2e21fe0ad97128ed262f993a725f7165b70ba))
* **case-studies:** what the crew caught, and what it cost the orchestrator to learn it ([c9aed56](https://github.com/noctua84/nescio-ai/commit/c9aed569319347d7fb212442f4b91c0bb8fcf255))
* **harvest:** rewrite the watermark steps and record ADR 0003 ([7d0562b](https://github.com/noctua84/nescio-ai/commit/7d0562be5d0594b2d350c28b2c11871ea7b896ed))
* **issues:** migrate to issue forms and document what earns a roadmap line ([ca1f546](https://github.com/noctua84/nescio-ai/commit/ca1f546f1e21dabf38cb273bae1fed3fe393bc12))
* **memory:** record ADRs 0001-0002 on frameworks and memory retrieval ([71248b9](https://github.com/noctua84/nescio-ai/commit/71248b94e06b30d52ece457045468dac6ee6a0d0))
* **memory:** record ADRs 0001-0002 on frameworks and memory retrieval ([3a2fa97](https://github.com/noctua84/nescio-ai/commit/3a2fa979d5207e5dc4f53a610478725ef64b6a1e))
* **plans:** track the drift-check plan under .sisyphus/ ([44e66ed](https://github.com/noctua84/nescio-ai/commit/44e66ed93fcac1318891998bf67de1a83403ee0c))
* **roadmap:** document the drift check and the allow-list policy ([288a817](https://github.com/noctua84/nescio-ai/commit/288a817df293bed938f5fd6c737d43d61869eda0))
* **roadmap:** reconcile against current implementation and open issues ([5281661](https://github.com/noctua84/nescio-ai/commit/5281661e1ab12f5e13ae42ccb17e6646e4f3d527))
* **roadmap:** reconcile against current implementation and scope to planned features ([8bc71ac](https://github.com/noctua84/nescio-ai/commit/8bc71ac2dffb78737c7f353322fc6d12e9b17f63))
* **specs:** propose six team workflow patterns from production team use ([e0264dd](https://github.com/noctua84/nescio-ai/commit/e0264ddcc63a4e7697f3c52691e8fbd52b058258))

## [1.3.1](https://github.com/noctua84/nescio-ai/compare/v1.3.0...v1.3.1) (2026-08-26)


### Bug Fixes

* **docs:** restore the homepage navigation rail ([5f87c07](https://github.com/noctua84/nescio-ai/commit/5f87c072b64dd0f0c9b0434d70a57676efb9c5d4))
* **docs:** restore the homepage navigation rail ([28719ac](https://github.com/noctua84/nescio-ai/commit/28719acba3846496d855ba50862bf5a15557bdda))
* **docs:** stop diagrams colliding with the sidebars ([1d5c8ea](https://github.com/noctua84/nescio-ai/commit/1d5c8ea4e1d07e4df17e6b36700c43fd3bcbbfc0))
* **docs:** stop diagrams colliding with the sidebars ([616caa0](https://github.com/noctua84/nescio-ai/commit/616caa0c0f04fd02babc348e74230bba19136a08))


### Documentation

* **design:** mark the docs-site mockup as a point-in-time snapshot ([b7fe192](https://github.com/noctua84/nescio-ai/commit/b7fe1921f0c7ac2d8f2448bfacf243ac2257662f))
* mark the docs-site mockup as a point-in-time snapshot ([55cd5af](https://github.com/noctua84/nescio-ai/commit/55cd5af208ff7b2d781241dc663c8555c245cb57))
* **plans:** fix stale path to the docs-site mockup ([0185452](https://github.com/noctua84/nescio-ai/commit/01854528dfa21af6a4187ed10279dbebac132e37))

## [1.3.0](https://github.com/noctua84/nescio-ai/compare/v1.2.0...v1.3.0) (2026-08-23)


### Features

* add a dedicated implementer agent and delivery-boundary routing ([d463744](https://github.com/noctua84/nescio-ai/commit/d463744be48753b18622f947fa27802e65ea4bec))
* **agents:** add builder, the crew's dedicated implementer ([517921e](https://github.com/noctua84/nescio-ai/commit/517921e8e5a597c65dcfaebe133cdbbdd7067675))
* **brand:** add brand generator package with shared palette ([a02cc37](https://github.com/noctua84/nescio-ai/commit/a02cc3781e5d3784cade94511581265b5d45a014))
* **brand:** brand package — shared palette, tokenised diagrams, self-hosted fonts ([4365423](https://github.com/noctua84/nescio-ai/commit/43654236ccd575a69985fd43abe67fc875937dfd))
* **brand:** tokenise diagrams, self-host fonts, outline the wordmark ([b865d7e](https://github.com/noctua84/nescio-ai/commit/b865d7e95d0115a514e2e0de3a2016ab31decea1))
* **docs:** build the real site — schemes, catalog, hero, diagrams ([b7bd1ae](https://github.com/noctua84/nescio-ai/commit/b7bd1aefd0198356e39ebbc3e01b190959486a57))
* **docs:** publish the token-usage toolkit, anonymized ([a3f1ed9](https://github.com/noctua84/nescio-ai/commit/a3f1ed925f804f073c8ee817b8210e9efbeee7a5))
* **docs:** the real site — schemes, catalog, hero, inlined diagrams ([82450dd](https://github.com/noctua84/nescio-ai/commit/82450dd26ad4f9d6b86dbd413c6e398ae1645381))
* **orchestrator:** add Delivery Boundary Check to PLAN ([4078caa](https://github.com/noctua84/nescio-ai/commit/4078caa4f0edba09bf36c78af95c116f49499595))
* **orchestrator:** dispatch implementation tasks to builder ([8f461d0](https://github.com/noctua84/nescio-ai/commit/8f461d07e65ee63ef6635058b30e7fcd32780843))
* **theme:** register builder in the philosopher theme as archimedes ([c26cc2b](https://github.com/noctua84/nescio-ai/commit/c26cc2bdbacbc94de2fc2c51905b8580038afc92))


### Bug Fixes

* **agents:** green CI and close the implementer review findings ([6d6e632](https://github.com/noctua84/nescio-ai/commit/6d6e63248ecdca7d4d6a2c100d30268152ac6d8c))
* **docs:** let diagrams break out of the article column ([124d556](https://github.com/noctua84/nescio-ai/commit/124d55643c7a61c8b0b38bcacdfc3e5d0c56497a))
* **docs:** let diagrams break out of the article column ([f19f996](https://github.com/noctua84/nescio-ai/commit/f19f996a4c825f40247c95d16e4a4656b9188294))
* make framework tests theme-aware and independent of memory/ ([668a69e](https://github.com/noctua84/nescio-ai/commit/668a69e391a1c7f736c3fbf28eb76d5d64adf88b))
* **release:** keep uv.lock version in step with pyproject.toml ([e8f0104](https://github.com/noctua84/nescio-ai/commit/e8f01040c9fb30c31915ba22e39563d3ef541573))
* **release:** keep uv.lock version in step with pyproject.toml ([db5a628](https://github.com/noctua84/nescio-ai/commit/db5a628fb05e6da9053595341fc3524fb65c734b))
* **theme:** preserve charter line endings when switching themes ([1c6fba7](https://github.com/noctua84/nescio-ai/commit/1c6fba733577ad43b7bc478196c2877f407000e1)), closes [#82](https://github.com/noctua84/nescio-ai/issues/82)


### Documentation

* **orchestrator:** disambiguate the controller's own re-verification step ([d948e58](https://github.com/noctua84/nescio-ai/commit/d948e58e0c3f79761889cc022fda8bbc535ea022))
* **plans:** correct the test command and account for the generated catalog ([c7e8b71](https://github.com/noctua84/nescio-ai/commit/c7e8b71b4e2cdc231f6a5c8933d29e6555eaf214))
* **plans:** implementation plan for the builder agent and boundary gate ([68f7df3](https://github.com/noctua84/nescio-ai/commit/68f7df307e38a372440c08a1a2015b6a6716d0b4))
* **specs:** design a dedicated implementer agent and delivery-boundary routing ([9b28db3](https://github.com/noctua84/nescio-ai/commit/9b28db3233383e281c77a0b744359a5b6b6ffa15))
* **usage:** read the Aug-13 step change as a plan change, not a regression ([b0c2569](https://github.com/noctua84/nescio-ai/commit/b0c256918b852fdad55c0d23fb59f9020f55764e))

## [1.2.0](https://github.com/noctua84/nescio-ai/compare/v1.1.1...v1.2.0) (2026-08-19)


### Features

* **docs:** add documentation site pipeline and design system ([e30ceae](https://github.com/noctua84/nescio-ai/commit/e30ceae065e23d460acb7806a667507019479d60))
* **docs:** documentation site pipeline and design system ([146ba09](https://github.com/noctua84/nescio-ai/commit/146ba0967d3b970806ccb689c00de1b337b16323))
* **learning-loop:** compute the generated half of readiness.md from the learning trail ([04d39cf](https://github.com/noctua84/nescio-ai/commit/04d39cf0eba91345c0af47e33af4295b97ad0d83))

## [1.1.1](https://github.com/noctua84/nescio-ai/compare/v1.1.0...v1.1.1) (2026-08-18)


### Bug Fixes

* **record_stop:** record repo_root and transcript_path in trail records ([#66](https://github.com/noctua84/nescio-ai/issues/66)) ([5340c3c](https://github.com/noctua84/nescio-ai/commit/5340c3c527988f58b742ab2f72118c387341692c))

## [1.1.0](https://github.com/noctua84/nescio-ai/compare/v1.0.0...v1.1.0) (2026-08-18)


### Features

* **orchestrator:** verify implementer commits landed on the intended branch ([#61](https://github.com/noctua84/nescio-ai/issues/61)) ([da8d14f](https://github.com/noctua84/nescio-ai/commit/da8d14ff75e17cd2a07d170b66e766b3fdab6b39)), closes [#54](https://github.com/noctua84/nescio-ai/issues/54)


### Bug Fixes

* **harvest:** guard console encoding + correct the staging docs ([#56](https://github.com/noctua84/nescio-ai/issues/56)) ([362d381](https://github.com/noctua84/nescio-ai/commit/362d3814fb09d6a015f62c88f32705b78a81b8d8))
* **install:** don't destroy a working symlink on a failed recreate ([#44](https://github.com/noctua84/nescio-ai/issues/44)) ([e3b09d2](https://github.com/noctua84/nescio-ai/commit/e3b09d2e8ab4cd21da0bf917d558d8814a43d6fd))
* **promote:** preserve note content on overwrite + reindex MEMORY.md ([#45](https://github.com/noctua84/nescio-ai/issues/45)) ([2ce5572](https://github.com/noctua84/nescio-ai/commit/2ce5572b0b195a16a6a779a7eaa7d855ea8e7ed4))
* **wiki_lint:** only lint real notes, not operational files ([#46](https://github.com/noctua84/nescio-ai/issues/46)) ([e687208](https://github.com/noctua84/nescio-ai/commit/e68720814d341f0757c5824527698c1c8931d1f6))


### Documentation

* add compatibility badges to README (Python / platform / license / CI) ([#47](https://github.com/noctua84/nescio-ai/issues/47)) ([e397789](https://github.com/noctua84/nescio-ai/commit/e397789722de37f12112409b484836c3e956f00b))
* add ROADMAP.md ([#50](https://github.com/noctua84/nescio-ai/issues/50)) ([9b77306](https://github.com/noctua84/nescio-ai/commit/9b7730660a8f3e66fa7b0b8218db1b95315853b3))
* bring the roadmap and its README summary current ([#57](https://github.com/noctua84/nescio-ai/issues/57)) ([72ba97a](https://github.com/noctua84/nescio-ai/commit/72ba97ada3a9b86bf69b3be0a89bb1dfbe921802))
* settings.json per-part selection — spec + implementation plan (Layer A1) ([#48](https://github.com/noctua84/nescio-ai/issues/48)) ([27b2299](https://github.com/noctua84/nescio-ai/commit/27b229917bf96e0fbd61827f848db0ed9b9eef8b))
* tag [#60](https://github.com/noctua84/nescio-ai/issues/60) with milestone 1.1 ([#62](https://github.com/noctua84/nescio-ai/issues/62)) ([0048bfe](https://github.com/noctua84/nescio-ai/commit/0048bfe7501b7f074f2602c760f3dffd1c937033))
