import os
import asyncio

import discord
from discord import app_commands
from dotenv import load_dotenv
import yt_dlp

# Carrega variáveis do .env na inicialização.
load_dotenv()

# Opcional: defina DISCORD_GUILD_ID no .env para sync mais rápido em um servidor específico.
GUILD_ID = os.getenv("DISCORD_GUILD_ID")
GUILD = discord.Object(id=int(GUILD_ID)) if GUILD_ID else None


class meuPrimeiroBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(intents=intents)

        self.tree = app_commands.CommandTree(self)
        self.queue: list[tuple[str, str]] = []  # (audio_url, title)
        self.text_channel_id: int | None = None
        self.vc: discord.VoiceClient | None = None
        self.now_playing: str | None = None

    async def setup_hook(self):
        if GUILD:
            synced = await self.tree.sync(guild=GUILD)
            print(f"[sync] {len(synced)} comandos registrados no guild {GUILD.id}")
        else:
            synced = await self.tree.sync()
            print(f"[sync] {len(synced)} comandos registrados globalmente (pode demorar para aparecer)")

    async def on_ready(self):
        print(f" O bot {self.user} chegou com tudo!")

    async def ensure_voice(self, interaction: discord.Interaction) -> discord.VoiceClient:
        """Garante que o bot está no mesmo canal de voz do usuário."""
        if not interaction.user.voice or not interaction.user.voice.channel:
            raise ValueError("Entre em um canal de voz primeiro.")

        voice_channel = interaction.user.voice.channel
        vc = interaction.guild.voice_client

        if not vc or not vc.is_connected():
            vc = await voice_channel.connect()
        elif vc.channel != voice_channel:
            await vc.move_to(voice_channel)

        self.vc = vc
        return vc

    def _play_source(self, audio_url: str, title: str):
        """Inicia reprodução do áudio e agenda callback para a fila."""
        if not self.vc:
            return

        source = discord.FFmpegPCMAudio(
            audio_url,
            before_options="-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
            options="-vn",
        )
        self.vc.play(
            source,
            after=lambda e: asyncio.run_coroutine_threadsafe(self.on_track_end(), self.loop),
        )
        self.now_playing = title

    async def on_track_end(self):
        """Callback chamado ao terminar a faixa; inicia a próxima se houver fila."""
        if self.queue:
            next_url, next_title = self.queue.pop(0)
            self._play_source(next_url, next_title)
            if self.text_channel_id:
                channel = self.get_channel(self.text_channel_id)
                if channel:
                    await channel.send(f"Tocando: {next_title}")
        else:
            # Limpa status se a fila acabou.
            self.now_playing = None

    async def _handle_play(self, interaction: discord.Interaction, url: str):
        vc = await self.ensure_voice(interaction)
        self.text_channel_id = interaction.channel.id

        ydl_opts = {
            "format": "bestaudio/best",
            "quiet": True,
            "noplaylist": True,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            audio_url = info["url"]
            title = info.get("title", "Desconhecido")

        if vc.is_playing() or vc.is_paused():
            self.queue.append((audio_url, title))
            return await interaction.followup.send(f"Enfileirada: {title}")

        self._play_source(audio_url, title)
        await interaction.followup.send(f"Tocando: {title}")

    async def _handle_pause(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc or not vc.is_connected():
            return await interaction.response.send_message("Não estou em um canal de voz.", ephemeral=True)
        if not vc.is_playing():
            return await interaction.response.send_message("Nada tocando para pausar.", ephemeral=True)
        vc.pause()
        await interaction.response.send_message("Pausado.")

    async def _handle_skip(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc or not vc.is_connected():
            return await interaction.response.send_message("Não estou em um canal de voz.", ephemeral=True)
        if not vc.is_playing() and not vc.is_paused():
            return await interaction.response.send_message("Nada para pular.", ephemeral=True)
        vc.stop()  # dispara callback para próxima faixa
        await interaction.response.send_message("Pulando...")

    async def _handle_leave(self, interaction: discord.Interaction):
        vc = interaction.guild.voice_client
        if not vc or not vc.is_connected():
            return await interaction.response.send_message("Não estou em um canal de voz.", ephemeral=True)
        self.queue.clear()
        self.text_channel_id = None
        self.now_playing = None
        await vc.disconnect()
        await interaction.response.send_message("Saí do canal e limpei a fila.")


bot = meuPrimeiroBot()


@bot.tree.command(name="ola-newbas", description="Primeiro comando do DK!", guild=GUILD)
async def ola_newbas(interaction: discord.Interaction):
    await interaction.response.send_message(
        content="Olá newbas, pinando muito por aí!? @everyone",
        allowed_mentions=discord.AllowedMentions(everyone=True),
    )


@bot.tree.command(name="dkzinn", description="The best player in the world", guild=GUILD)
async def dkzinn(interaction: discord.Interaction):
    await interaction.response.send_message(
        content=f"Hello @everyone, o mestre {interaction.user.mention} já está online. Quem vai dar bala?",
        allowed_mentions=discord.AllowedMentions(everyone=True),
    )


@bot.tree.command(name="joindk", description="Bot entra no seu canal de voz", guild=GUILD)
async def join_dk(interaction: discord.Interaction):
    try:
        vc = await bot.ensure_voice(interaction)
    except ValueError as err:
        return await interaction.response.send_message(str(err), ephemeral=True)

    await interaction.response.send_message(f"Entrando em {vc.channel.name}")


@bot.tree.command(name="playdk", description="Toca áudio de um link do YouTube", guild=GUILD)
@app_commands.describe(url="URL do vídeo no YouTube")
async def play_dk(interaction: discord.Interaction, url: str):
    """Baixa o áudio e toca no canal de voz atual do usuário; se já estiver tocando, enfileira."""
    try:
        await bot.ensure_voice(interaction)
    except ValueError as err:
        return await interaction.response.send_message(str(err), ephemeral=True)

    await interaction.response.defer(thinking=True)
    await bot._handle_play(interaction, url)


@bot.tree.command(name="pausedk", description="Pausa a música atual", guild=GUILD)
async def pause_dk(interaction: discord.Interaction):
    await bot._handle_pause(interaction)


@bot.tree.command(name="skipdk", description="Pula para a próxima música na fila", guild=GUILD)
async def skip_dk(interaction: discord.Interaction):
    await bot._handle_skip(interaction)


@bot.tree.command(name="leavedk", description="Bot sai do canal de voz e limpa a fila", guild=GUILD)
async def leave_dk(interaction: discord.Interaction):
    await bot._handle_leave(interaction)


@bot.tree.command(name="cleardk", description="Limpa mensagens recentes do canal", guild=GUILD)
@app_commands.describe(limit="Quantidade de mensagens a limpar (até 100)")
async def clear_dk(interaction: discord.Interaction, limit: int = 50):
    if not interaction.user.guild_permissions.administrator:
        return await interaction.response.send_message(
            "Apenas administradores podem usar este comando.",
            ephemeral=True,
        )

    if not isinstance(interaction.channel, discord.TextChannel):
        return await interaction.response.send_message("Só funciona em canais de texto.", ephemeral=True)

    limit = max(1, min(limit, 100))

    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        deleted = await interaction.channel.purge(limit=limit, check=lambda m: True)
    except discord.Forbidden:
        return await interaction.followup.send("Preciso da permissão de Gerenciar Mensagens.", ephemeral=True)

    await interaction.followup.send(f"Apagadas {len(deleted)} mensagens.", ephemeral=True)


TOKEN = os.getenv("DISCORD_BOT_TOKEN")
if not TOKEN:
    raise ValueError("Defina a variável de ambiente DISCORD_BOT_TOKEN com o token do bot no .env.")


bot.run(TOKEN)
