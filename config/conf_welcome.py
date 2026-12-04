"""Join / leave card configuration screens."""
import io

import discord

from config.conf_panel import ConfigView, PanelContent
from config import conf_welcome_settings as welcome_config


def _state(value):
    return '✅ Włączone' if value else '❌ Wyłączone'


class WelcomeView(ConfigView):
    def __init__(self, owner_id, guild=None):
        super().__init__(owner_id)
        self.guild = guild
        config = welcome_config.load_config()
        for button, key, label in ((self.join, 'join', 'Powitania'), (self.leave, 'leave', 'Pożegnania')):
            button.label = f"{label}: {'tak' if config[key] else 'nie'}"
            button.style = discord.ButtonStyle.success if config[key] else discord.ButtonStyle.secondary
        self.auto_role.label = f"Ranga po dołączeniu: {'tak' if config['auto_role'] else 'nie'}"
        self.auto_role.style = discord.ButtonStyle.success if config['auto_role'] else discord.ButtonStyle.secondary

    def content(self, notice=None):
        config = welcome_config.load_config()
        content = PanelContent(title='⚙️ Powitania i pożegnania',
                               description='Grafika na kanale, gdy ktoś dołączy do serwera lub z niego wyjdzie '
                                           '(zamiast MEE6 — pamiętaj, żeby wyłączyć tam powitania).')
        content.add_field(name='Powitania', value=_state(config['join']))
        content.add_field(name='Pożegnania', value=_state(config['leave']))
        channel = f"<#{config['channel_id']}>" if config['channel_id'] else '❌ nie wybrano — nic nie jest wysyłane'
        content.add_field(name='Kanał wysyłki', value=channel, action='channel')
        content.add_field(name='Ranga po dołączeniu', value=self._role_text(config), action='role')
        if notice:
            content.add_field(name='Wynik', value=notice)
        content.set_footer(text='Podgląd wysyła grafikę tylko Tobie, na Twoim profilu.')
        return content

    def _role_text(self, config):
        if not config['auto_role']:
            return '❌ Wyłączone'
        if self.guild is not None:
            from commands.welcome import join_role
            role = join_role(self.guild, config)
            if role is not None:
                return f'✅ {role.mention}'
        if config['role_id']:
            return f"⚠️ <@&{config['role_id']}> (nie znaleziono rangi)"
        return f"✅ domyślnie **{welcome_config.DEFAULT_ROLE_NAME}**"

    async def _save(self, interaction, notice, **changes):
        welcome_config.update_config(**changes)
        view = WelcomeView(self.owner_id, interaction.guild)
        await self.show(interaction, view, view.content(notice))

    @discord.ui.button(label='Powitania', row=0)
    async def join(self, interaction, button):
        value = not welcome_config.load_config()['join']
        await self._save(interaction, f"Powitania: {'włączone' if value else 'wyłączone'}.", join=value)

    @discord.ui.button(label='Pożegnania', row=0)
    async def leave(self, interaction, button):
        value = not welcome_config.load_config()['leave']
        await self._save(interaction, f"Pożegnania: {'włączone' if value else 'wyłączone'}.", leave=value)

    @discord.ui.button(label='Ranga po dołączeniu', row=0)
    async def auto_role(self, interaction, button):
        value = not welcome_config.load_config()['auto_role']
        await self._save(interaction, f"Ranga po dołączeniu: {'włączona' if value else 'wyłączona'}.", auto_role=value)

    @discord.ui.button(label='Wybierz kanał', style=discord.ButtonStyle.primary, row=1)
    async def channel(self, interaction, button):
        view = WelcomeChannelView(self.owner_id)
        await self.show(interaction, view, view.content())

    @discord.ui.button(label='Wybierz rangę', style=discord.ButtonStyle.primary, row=1)
    async def role(self, interaction, button):
        view = WelcomeRoleView(self.owner_id)
        await self.show(interaction, view, view.content())

    @discord.ui.button(label='Podgląd powitania', row=1)
    async def preview_join(self, interaction, button):
        await self._preview(interaction, True)

    @discord.ui.button(label='Podgląd pożegnania', row=1)
    async def preview_leave(self, interaction, button):
        await self._preview(interaction, False)

    async def _preview(self, interaction, joining):
        from commands.welcome import build_member_card

        await interaction.response.defer(ephemeral=True, thinking=True)
        member = interaction.guild.get_member(interaction.user.id) if interaction.guild else None
        if member is None:
            await interaction.followup.send('Nie można odczytać Twojego profilu na serwerze.', ephemeral=True)
            return
        png = await build_member_card(member, joining)
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename='podglad.png'), ephemeral=True)

    @discord.ui.button(label='Wróć do konfiguracji', row=2)
    async def back(self, interaction, button):
        from config.conf_menu import ConfigHomeView
        view = ConfigHomeView(self.owner_id)
        await self.show(interaction, view, view.content())


class WelcomeChannelView(ConfigView):
    def content(self):
        return PanelContent(title='⚙️ Powitania → Kanał wysyłki',
                            description='Wybierz kanał grafik powitań i pożegnań.')

    @discord.ui.select(cls=discord.ui.ChannelSelect,
                       channel_types=[discord.ChannelType.text, discord.ChannelType.news],
                       placeholder='Wybierz kanał wysyłki…')
    async def channel(self, interaction, select):
        channel = interaction.guild.get_channel(select.values[0].id) if interaction.guild else None
        if channel is None:
            await interaction.response.send_message('Nie można odczytać tego kanału. Spróbuj ponownie.', ephemeral=True)
            return
        permissions = channel.permissions_for(interaction.guild.me)
        if not all((permissions.view_channel, permissions.send_messages, permissions.attach_files)):
            await interaction.response.send_message(
                'Bot potrzebuje dostępu do kanału, wysyłania wiadomości i załączania plików.', ephemeral=True)
            return
        welcome_config.update_config(channel_id=channel.id)
        view = WelcomeView(self.owner_id, interaction.guild)
        await self.show(interaction, view, view.content(f'Zapisano kanał <#{channel.id}>.'))

    @discord.ui.button(label='Wróć do powitań', row=1)
    async def back(self, interaction, button):
        view = WelcomeView(self.owner_id, interaction.guild)
        await self.show(interaction, view, view.content())


class WelcomeRoleView(ConfigView):
    def content(self):
        return PanelContent(title='⚙️ Powitania → Ranga po dołączeniu',
                            description='Wybierz rangę, którą bot nada każdemu nowemu członkowi. '
                                        'Ranga bota musi być wyżej na liście ról niż wybrana ranga.')

    @discord.ui.select(cls=discord.ui.RoleSelect, placeholder='Wybierz rangę…')
    async def pick(self, interaction, select):
        role = select.values[0]
        me = interaction.guild.me if interaction.guild else None
        if me is None or not me.guild_permissions.manage_roles:
            await interaction.response.send_message('Bot potrzebuje uprawnienia „Zarządzanie rolami”.', ephemeral=True)
            return
        if role.managed or role.is_default() or role >= me.top_role:
            await interaction.response.send_message(
                'Bot nie może nadać tej rangi (rola integracji, @everyone albo wyżej niż ranga bota).', ephemeral=True)
            return
        welcome_config.update_config(role_id=role.id, auto_role=True)
        view = WelcomeView(self.owner_id, interaction.guild)
        await self.show(interaction, view, view.content(f'Nowi członkowie dostaną rangę {role.mention}.'))

    @discord.ui.button(label='Wróć do powitań', row=1)
    async def back(self, interaction, button):
        view = WelcomeView(self.owner_id, interaction.guild)
        await self.show(interaction, view, view.content())
