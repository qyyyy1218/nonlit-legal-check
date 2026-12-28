# Round72 — 上市公司收购及保荐持续督导的独立待核项目

## Scope and limits
R72 adds two additional **local planning/mapping** contexts. Existing five project types and 30 rules remain unchanged by content; eight further independently written conditional pending-review suggestions are added. Select one explicitly supported board: 沪市主板、深市主板、科创板、创业板. Other boards (including 北交所) remain outside this release's independently verified scope, not a statement of their legal applicability.

### 上市公司收购
This profile is restricted to a confirmed Shanghai/Shenzhen listed-company acquisition project, not any general equity transfer or unlisted acquisition. The local matter schema requires:
- Exactly one `acquired_company` (被收购上市公司).
- At least one explicitly identified `acquirer_company` (收购人（企业，待身份确认）). It is independent of the target, so its parent link must be empty; the tool does not assert that it already controls the target or is a concert party. Acquirer identity is not authenticated by the role or company-code format. No natural-person acquirer, unknown counterparties, personal identity documents or automatically generated shareholders are supported by this minimal project profile.
- Explicitly known subsidiaries may attach to target, corporate acquirer or another subsidiary. Unknown percentage is allowed with review flag; no guessed ownership. Individuals cannot be substituted for corporate roles.

The lawyer must identify actual transaction form (agreement/offer/indirect/other), persons and entities in the legally relevant scope, equity calculation, approvals and exemptions. Do not infer agreement, actual control, concerted action, mandatory offer, reporting threshold or transaction validity from relationship fields or snippets. Ordinary unlisted share purchase/transfer, takeover of public companies on NEEQ and natural-person/mixed acquirer contexts require separate source and subject-role modeling; do not relabel those cases to run this profile.

### 持续督导
This is specifically a user-defined workpaper for **securities issuance/listing sponsorship continuous-supervision matters** of a Shanghai/Shenzhen listed issuer, not general indefinite corporate monitoring. It requires:
- Exactly one `supervised_company` (受持续督导上市公司).
- At least one explicitly identified `sponsor_company` (保荐机构（项目关联主体）); independent root, never as issuer's subsidiary. A proposed institution is not deemed to possess a valid appointment or authorization.
- Optional explicitly related issuer subsidiaries; no unrelated person or sponsor personnel queries. Each selected subject has manually confirmed matter and date range.

The actual securities issuance, applicable exchange rules, sponsor appointment/replacement, statutory supervision period and unresolved items must be reviewed by the responsible professionals. The report period supplied by the user is a review window, **not automatically a statutory supervision deadline**. No recurring checks, reminders, automated schedule, regulator reports or professional sponsor obligations are performed. Other regimes such as merger/restructuring financial-adviser continuous supervision, listed-company post-acquisition financial-adviser supervision and ongoing public-company compliance cannot be automatically treated as the same sponsorship project; use appropriate separate matter/rules and professionally review.

## Use
Select the context and board in authorized local Excel/CSV import. Explicitly confirm every included row, role, matter, applicable period and relationships. Roles and plan proposals remain pending; staging fingerprint confirmation is separate. New generic four-sheet first sheets are 上市公司收购主体 or 持续督导项目主体; all groups require explicit mapping. The historical IPO/refinancing blank remains limited to its prior approved context. Local new root/counterparty roles do not automatically have official single-document or provider query rights; prior explicit corporate/identity/source gates remain in effect. New candidate roles only support pending workpaper planning/mapping until independent official intake workflows are separately validated. No real case/client material, credentials, unsupported automatic provider or site query was used.

## Primary source review, 2026-12-27
- [证监会令第227号《关于修改部分证券期货规章的决定》](https://www.csrc.gov.cn/csrc/c101953/c7547341/content.shtml), 2025-03-27 issuance, publicly released/effective 2025-03-28. Official attachment republishes the amended 上市公司收购管理办法 (printed pages 290 onward) and 证券发行上市保荐业务管理办法 (printed pages 230 onward). Current official searches on review date located the 2025 consolidated text and no newer promulgated replacement; lawyer must verify actual effective rules and exchange-specific requirements at assignment time.
- Acquisition: Articles 3–9, 12–14 and 83 were read in the revised text. Corporate acquirer ineligibility relates to specified debt and regulatory conditions, requiring factual/legal assessment. The 2025 Article 6 also has natural-person-specific rules; those records are excluded in this release. Article 7–8 target-side conduct, Article 9 adviser, Article 71 post-acquisition adviser scope are distinct; this profile only adds conditional source-review suggestions, not statutory findings or automatic ongoing monitoring.
- Sponsorship: Articles 16,20,28–29,43–45,54,56 read in 2025 consolidated text. Crucially Article 29 delegates the continuous-supervision period to securities exchanges; old 2020 versions' absolute year-count periods are **not imported** as current general law. Article 28 sets sponsor's actual work and Article 54 information duties; a lawyer-support workpaper cannot discharge a sponsor's statutory duties. Unfinished items are not assumed resolved on expiry.
- Eight clean-room paraphrased suggestions (acquisition 5, supervision 3) are all PENDING_REVIEW. No broad claim of full legal/regulatory coverage or evidence clearance.

## Verification commands
```powershell
python -B -X utf8 -m unittest discover -s tests -p test_round72_business_scope.py -v
python -B -X utf8 -m unittest discover -s tests -p test_scope.py -v
```
Synthetic fixtures exercise actual Tk import/confirmation, the stage CLI, actual Tk and CLI generic four-sheet export, SHA/DB preservation, unknown/unverified state and negative missing/invalid role, board, incorrect affiliation and old historical template. The new contexts initialize no automatic task queue or recurring search. Existing scopes/site/identity/zero-result guard unchanged. This scope module is integrated with exact-byte Git packaging. Other parallel features are not implied by this integration.

