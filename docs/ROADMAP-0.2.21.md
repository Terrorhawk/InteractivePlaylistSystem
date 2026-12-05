# 0.2.21 proposal: monitor announcements / narrowcasting

Status: planned for discussion; not implemented in 0.2.20-alpha5.

Allow the existing event monitor to periodically display announcements such as **No smoking inside**, then return to the music screen. Playback continues throughout.

## Requested behavior

- Configure messages per event from Layout settings.
- Enable or disable announcements.
- Set an interval and display duration: for example, show an announcement for one minute every ten minutes.
- Automatically return to the current track and queue afterwards.

## Proposed first version

- Several text announcements, each with a title, message and configurable colors; optional limited formatting using the existing offline-message formatter.
- Show enabled messages in sequence, with preview/test and stop-test controls.
- Use server time so monitors assigned to the same event show the same announcement together.
- Keep rendering lightweight for Raspberry Pi 2.

## Choices to confirm before implementation

- Interval semantics: ten minutes from the start of one announcement to the start of the next, or ten minutes of music display between announcements? Proposed default: start-to-start.
- Whether messages should also appear during a live show or while the jukebox is offline.
- Countdown/celebration priority. Proposed default: countdown and celebration take priority over announcements.
- Whether images are needed in the first version or can follow later.
