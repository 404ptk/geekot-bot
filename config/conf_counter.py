"""Member counter configuration: channel, text before the number, bots, on/off."""
import discord

from config.conf_panel import ConfigView, PanelContent
from config import conf_counter_settings as counter_config


class CounterView(ConfigView):
    def __init__(self, owner_id, guild):
        super().__init__(owner_id)
        self.guild = guild
        config = counter_config.load_config()
        self.toggle.label = 'Wyłącz licznik' if config['enabled'] else 'Włącz licznik'
        self.toggle.style = discord.ButtonStyle.danger if config['enabled'] else discord.ButtonStyle.success
        self.bots.label = f"Boty: {'wliczane' if config['bots'] else 'pomijane'}"

    def content(self, notice=None):
        from commands.member_counter import channel_name, member_count

        config = counter_config.load_config()
        content = PanelContent(title='⚙️ Licznik członków',
                               description='Bot co 10 minut wpisuje liczbę członków serwera na końcu nazwy kanału '
                                           '(zamiast bota ServerStats).')
        content.add_field(name='Licznik', value='✅ Włączony' if config['enabled'] else '❌ Wyłączony')
        channel = f"<#{config['channel_id']}>" if config['channel_id'] else '❌ nie wybrano'
        content.add_field(name='Kanał', value=channel, action='channel')
        content.add_field(name='Tekst przed liczbą', value=f"`{config['prefix']}`" if config['prefix'] else '(brak)',
                          action='prefix')
        if self.guild is not None:
            preview = channel_name(config['prefix'], member_count(self.guild, config['bots']))
            content.add_field(name='Podgląd nazwy', value=f'**{preview}**')
        if notice:
            content.add_field(name='Wynik', value=notice)
        content.set_footer(text='Discord pozwala zmienić nazwę kanału najwyżej 2 razy na 10 minut. '
                                'Bot potrzebuje uprawnienia „Zarządzanie kanałami”.')
        return content

    async def _refresh(self, interaction, notice, **changes):
        if changes:
            counter_config.update_config(**changes)
        view = CounterView(self.owner_id, interaction.guild)
        await self.show(interaction, view, view.content(notice))

    @discord.ui.button(label='Licznik', row=0)
    async def toggle(self, interaction, button):
        enabled = not counter_config.load_config()['enabled']
        counter_config.update_config(enabled=enabled)
        notice = 'Wyłączono licznik.'
        if enabled:
            from commands.member_counter import update_counter
            _, notice = await update_counter(interaction.client)
            notice = f'Włączono licznik. {notice}'
        await self._refresh(interaction, notice)

    @discord.ui.button(label='Boty', row=0)
    async def bots(self, interaction, button):
        value = not counter_config.load_config()['bots']
        await self._refresh(interaction, f"Boty {'są wliczane' if value else 'są pomijane'} od następnego odświeżenia.",
                            bots=value)

    @discord.ui.button(label='Odśwież teraz', row=0)
    async def refresh(self, interaction, button):
        from commands.member_counter import update_counter
        _, notice = await update_counter(interaction.client)
        await self._refresh(interaction, notice)

    @discord.ui.button(label='Wybierz kanał', style=discord.ButtonStyle.primary, row=1)
    async def channel(self, interaction, button):
        view = CounterChannelView(self.owner_id)
        await self.show(interaction, view, view.content())

    @discord.ui.button(label='Zmień tekst', style=discord.ButtonStyle.primary, row=1)
    async def prefix(self, interaction, button):
        await interaction.response.send_modal(PrefixModal(self))

    @discord.ui.button(label='Wróć do konfiguracji', row=2)
    async def back(self, interaction, button):
        from config.conf_menu import ConfigHomeView
        view = ConfigHomeView(self.owner_id)
        await self.show(interaction, view, view.content())


class PrefixModal(discord.ui.Modal, title='Tekst przed liczbą członków'):
    text = discord.ui.Label(text='Tekst przed liczbą',
                            description='Np. „Liczba: ” albo „🧙 | ”. Spacja na końcu też się liczy.',
                            component=discord.ui.TextInput(max_length=90, required=False))

    def __init__(self, panel):
        super().__init__(timeout=600)
        self.panel = panel
        self.text.component.default = counter_config.load_config()['prefix']

    async def interaction_check(self, interaction):
        return await self.panel.interaction_check(interaction)

    async def on_submit(self, interaction):
        prefix = self.text.component.value or ''
        await self.panel._refresh(interaction, f'Zapisano tekst `{prefix}`. Nazwa zmieni się przy odświeżeniu.',
                                  prefix=prefix)

    async def on_error(self, interaction, error):
        await self.panel.on_error(interaction, error, None)


class CounterChannelView(ConfigView):
    def content(self):
        return PanelContent(title='⚙️ Licznik członków → Kanał',
                            description='Wybierz kanał, którego nazwa będzie pokazywać liczbę członków '
                                        '(zwykle kanał głosowy, do którego nikt nie może dołączyć).')

    @discord.ui.select(cls=discord.ui.ChannelSelect,
                       channel_types=[discord.ChannelType.voice, discord.ChannelType.text,
                                      discord.ChannelType.stage_voice, discord.ChannelType.category],
                       placeholder='Wybierz kanał…')
    async def channel(self, interaction, select):
        channel = interaction.guild.get_channel(select.values[0].id) if interaction.guild else None
        if channel is None:
            await interaction.response.send_message('Nie można odczytać tego kanału. Spróbuj ponownie.', ephemeral=True)
            return
        if not channel.permissions_for(interaction.guild.me).manage_channels:
            await interaction.response.send_message(
                'Bot potrzebuje uprawnienia „Zarządzanie kanałami” dla tego kanału.', ephemeral=True)
            return
        counter_config.update_config(channel_id=channel.id)
        view = CounterView(self.owner_id, interaction.guild)
        await self.show(interaction, view, view.content(f'Zapisano kanał <#{channel.id}>.'))

    @discord.ui.button(label='Wróć do licznika', row=1)
    async def back(self, interaction, button):
        view = CounterView(self.owner_id, interaction.guild)
        await self.show(interaction, view, view.content())
