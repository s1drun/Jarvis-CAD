# Jarvis-CAD privacy policy

Jarvis-CAD is a free, open source program that you install and run on your own PC. Its developer runs no server for it, and the program sends the developer nothing.

## Where your requests go

You choose which AI answers you:

- **Local mode:** an AI model on your own PC answers. Your requests aren't sent to an AI company.
- **Claude mode:** your messages go to Anthropic, together with what is needed to answer them: the recent conversation, things you asked Jarvis to remember, pictures or screenshots you ask about, and results such as calendar events or details of your CAD part. Anthropic's own privacy policy applies to that data.

A new installation starts in Claude mode, which only works after you add your own Anthropic key. The `game_mode` setting, on by default, switches from local mode to Claude while a game is running. Set `game_mode = false` to stay local.

## Google Calendar (optional)

- **What it accesses:** the calendars of the Google account you sign in with, to read events, and to add or remove events when you ask.
- **Where that data goes:** in local mode it is used on your PC only. In Claude mode, the events needed for an answer go to Anthropic. It is not sold, used for advertising, or sent to the developer.
- **Storage:** the Google sign-in token is kept in a file on your PC. Deleting the file, or removing access at [myaccount.google.com/permissions](https://myaccount.google.com/permissions), ends all access.

## Other services

These are contacted only when you use the feature, in either mode:

- **Weather:** your city goes to Open-Meteo.
- **Music:** your commands go to Spotify, if you connect it.
- **Bus times:** stop names go to the public Tartu timetable service, if you set them up.
- **Use from your phone:** the connection runs through Tailscale, if you set it up. Phone reminders travel encrypted through your browser maker's push service.
- **Downloads:** the voice features download their speech models the first time.

## What is kept on your PC

Parts, conversations, memories, reminders, settings and a log are kept on your PC, in Jarvis's data folder. Outside a private chat, the log can contain what you said. You can delete these files at any time. A private chat is not saved.

## Contact

Use the [issues page](https://github.com/s1drun/Jarvis-CAD/issues) on GitHub. It is public, so don't post private information there.

Last updated 2026-12-29.
