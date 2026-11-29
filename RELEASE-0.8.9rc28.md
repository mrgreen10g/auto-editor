# 0.8.9rc28 — microphone sync and silent edges in Russian Shorts

- Corrected microphone synchronization coverage: a verified correlation anchor covers its entire 12-second window, not only the distance between window centres. The previous calculation rejected all five supplied short recordings despite strong, consistent speech matches.
- Consistently stronger speech anchors are used for clock fitting when available. Weaker handling noise at recording edges no longer invents clock drift during verification of the encoded result. Independent recordings and edits in the middle remain rejected.
- Negligible estimated drift (at most 15 ms over the recording, with residual validation) is treated as a constant offset. Such recordings bypass atempo entirely; gain, denoising and the voice processing chain are unchanged.
- Shorts pause cleanup removes silent intervals touching the recording start/end completely, retaining safety padding beside speech. It no longer leaves tiny orphan frames from the presenter sitting down or leaving. Internal pauses and quiet recognized words retain their protections. The existing pause-cut setting remains respected.
- Microphone cache revision changed, so synchronization is rechecked on the next analysis.

## Private reference validation

The supplied archive contains five camera/microphone MP3 pairs, dated 26–30.11. All five previously failed synchronization coverage. All five now pass both initial matching and re-verification of the AAC output. Measured constant microphone offsets are approximately -9.14, -4.20, -4.83, -4.12 and -4.91 seconds; residuals at the 10-ms envelope resolution are no more than 10 ms.

Camera audio was placed in neutral video containers for exercising the actual video-copy/microphone-replacement path; the archive contains audio, not camera pictures. The tests retain the supplied audio and use the application's pinned Russian recognition and voice-activity components. No private media or transcripts are included in this repository.

Checked retained source ranges:

| Date | First retained frame (s) | Last retained frame (s) |
| --- | ---: | ---: |
| 26.11 | 18.10 | 66.20 |
| 27.11 | 14.17 | 66.37 |
| 28.11 | 13.20 | 64.43 |
| 29.11 | 14.77 | 67.83 |
| 30.11 | 18.17 | 76.33 |

Recognized words were checked against the retained intervals. A real portrait Shorts export of the first pair also completed, with audio and expected duration. Regression tests cover silent recording edges, drift, wrong recordings, edits in the middle, quiet speech and absence of leftover edge frames.

Existing exported files and saved manual timelines are not overwritten. Re-run analysis to apply the fix.
