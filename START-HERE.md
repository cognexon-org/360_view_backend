# Run everything on your own computer, free

You need Windows, a Mac or Linux with at least 8 GB of memory and about 15 GB of free disk, and
[Docker Desktop](https://www.docker.com/products/docker-desktop).

1. Unzip the backend and the studio in the same place, for example both in Downloads. Older copies there do no harm:
   the newest studio is used, and the start file shows which folder that is.
2. Open Docker Desktop and wait until it says it is running.
3. **Windows:** double-click `start.bat` in this folder.
   **Mac or Linux:** open a terminal in this folder and run `bash start.sh`.
4. The studio opens at http://localhost:8088. Sign in with any mobile number. The code appears on the screen.

The first start downloads about 2 GB. Later starts take less than a minute.

| To do this | Windows | Mac or Linux |
| --- | --- | --- |
| Start | `start.bat` | `bash start.sh` |
| Start with a free public link | `share.bat` | `bash start.sh share` |
| Stop, keeping your projects | `stop.bat` | `bash start.sh stop` |

## On the phone

Connect the phone to the same Wi-Fi. The start file shows an address such as `192.168.1.5:8088`: open it in the
phone's browser, or type it as the server address in the Android app. The app's README says how GitHub builds the
app for you, free.

## Show it to someone else

`share` adds a public https link through a free Cloudflare quick tunnel. It works while your computer is on, and
the link changes each time. Anyone who has it can sign in, because this test set-up shows the sign-in code on the
screen, so use sample data only. A normal start closes the link again.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| Docker is not running | Open Docker Desktop and wait a minute |
| Only an older studio was found | Unzip the new Designer_Studio next to this folder and start again |
| The port is in use | Put `PT360_PORT=8090` in `.env` and start again |
| The phone cannot open the address | Check that both are on the same Wi-Fi. On Windows set that Wi-Fi to Private network. Or use `share` |
| Renders are slow | Normal without a graphics card: a draft takes under a minute, a finished photo several. With an NVIDIA card put `PT360_GPU=1` in `.env` |
| Renders look grainy | On Macs with an Apple chip and on ARM servers. Choose a higher quality, or render on an Intel or AMD machine |
| Anything else | `docker compose -p pt360 logs api worker vision` |

## Later: a server that is always on

Any Linux machine with Docker runs this the same way, including small ARM servers. Before real customers use it:
set `DEV_OTP_EXPOSE=false`, connect an SMS service for the sign-in codes, put it behind your own https address, and
make backups.
