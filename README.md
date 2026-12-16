# Craft Servers

Craft Servers is a website I built to run Minecraft servers on my own computer. You make a world, press start, and it runs in its own Docker container. From the world's page you can see who's online, read the chat, send console commands, make backups and roll back to one, and see graphs of CPU, memory and players.

I made it so my friends and I can play together on worlds I run myself, and so I can start and stop them from a web page instead of typing Docker commands. A world that nobody is on stops by itself after 15 minutes and makes a backup, so it isn't using my computer for nothing.

I built the backend with Python, FastAPI and SQLite, and it runs the servers through Docker. The frontend is React and TypeScript. You need to log in to use it, and GitHub Actions runs the tests on every push.
