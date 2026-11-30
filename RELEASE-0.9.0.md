# AutoEditor 0.9.0

- Uzbek combat long and short videos now use the same fight-night informational graphics as Russian combat: dark diagonal red/blue panels, numeric tiles, percentage indicators and context captions.
- Added Uzbek categories for records/results, KO/SUB, injuries/recovery, training/replacements, weight/height/age, strike rates/accuracy, grappling/control, timing/rounds, tactics/endurance, titles/rankings and event context. Spoken numbers become digits; qualifications, negations and conditional scenarios remain visible. Uncertain numeric speech is reviewed rather than silently accepted. Manual card overrides and forecast priority are retained.
- Explicit ordinal bout headings take precedence over editorial headings about individual fighters, avoiding fictitious extra bouts.
- The final Shorts invitation and adjacent closing Telegram promo form a separate outro in football and combat. Script parsing, existing-project repair and spoken boundary detection support this ending without a mandatory recap or farewell.
- A speech-timed Uzbek long-video invitation with downward arrows uses the same Shorts-safe layout as the Russian invitation. Telegram-only announcements do not create it. Teaser Shorts no longer require an invented forecast card.
- Presenter menu order: Sardor long, Sardor Shorts, Egor long, Egor Shorts (Russian UI labels). Football comes first, then combat. Internal IDs remain unchanged for existing projects and assets.
- Includes the 0.8.9rc28 microphone synchronization and silent-edge fixes. No voice gain/denoising changes in this update.

Validation includes the six supplied scripts, automated numeric/negation/outro tests, informational graphics in both orientations and export checks. Private recordings and scripts are not distributed. Audio examples already containing music cannot establish clean-source recognition accuracy; low-confidence values remain reviewable.

Reimport the script to correct previously misidentified bout headings. Re-run timing/analysis to rebuild automatic cards; saved manual timelines and existing exports are not overwritten.
