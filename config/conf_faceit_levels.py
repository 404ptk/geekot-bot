"""FACEIT level-change announcement configuration screens."""
import discord
from config.conf_panel import ConfigView, PanelContent
from config import conf_faceit_levels_settings as levels_config


def _state(value):
    return '✅ Włączone' if value else '❌ Wyłączone'


class FaceitLevelsView(ConfigView):
    def __init__(self, owner_id):
        super().__init__(owner_id)
        config = levels_config.load_config()
        self.toggle.label = 'Wyłącz śledzenie' if config['enabled'] else 'Włącz śledzenie'
        self.toggle.style = discord.ButtonStyle.danger if config['enabled'] else discord.ButtonStyle.success
        self.level_up.label = f"Level up: {'tak' if config['level_up'] else 'nie'}"
        self.level_up.style = discord.ButtonStyle.success if config['level_up'] else discord.ButtonStyle.secondary
        self.level_down.label = f"Level down: {'tak' if config['level_down'] else 'nie'}"
        self.level_down.style = discord.ButtonStyle.success if config['level_down'] else discord.ButtonStyle.secondary
        self.level_up.disabled = self.level_down.disabled = not config['enabled']

    def content(self, notice=None):
        config = levels_config.load_config()
        content = PanelContent(title='⚙️ Faceit → Zmiany levelu',
                               description='Grafika na kanale, gdy śledzony gracz wbije lub straci level.')
        content.add_field(name='Śledzenie', value=_state(config['enabled']))
        content.add_field(name='Level up', value=_state(config['level_up']))
        content.add_field(name='Level down', value=_state(config['level_down']))
        content.add_field(name='Kanał wysyłki', value=f"<#{config['channel_id']}>", action='channel')
        if notice:
            content.add_field(name='Wynik', value=notice)
        content.set_footer(text='Sprawdzane co 5 min razem z Faceit LIVE. Gracze z listy LIVE.')
        return content

    async def _save(self, interaction, notice, **changes):
        levels_config.update_config(**changes)
        view = FaceitLevelsView(self.owner_id)
        await self.show(interaction, view, view.content(notice))

    @discord.ui.button(label='Śledzenie', row=0)
    async def toggle(self, interaction, button):
        enabled = not levels_config.load_config()['enabled']
        await self._save(interaction, 'Włączono śledzenie.' if enabled else 'Wyłączono śledzenie.', enabled=enabled)

    @discord.ui.button(label='Level up', row=0)
    async def level_up(self, interaction, button):
        value = not levels_config.load_config()['level_up']
        await self._save(interaction, f"Level up: {'włączone' if value else 'wyłączone'}.", level_up=value)

    @discord.ui.button(label='Level down', row=0)
    async def level_down(self, interaction, button):
        value = not levels_config.load_config()['level_down']
        await self._save(interaction, f"Level down: {'włączone' if value else 'wyłączone'}.", level_down=value)

    @discord.ui.button(label='Wybierz kanał', style=discord.ButtonStyle.primary, row=1)
    async def channel(self, interaction, button):
        view = LevelsChannelView(self.owner_id)
        await self.show(interaction, view, view.content())

    @discord.ui.button(label='Wróć do Faceit', row=2)
    async def back(self, interaction, button):
        from config.conf_faceit import FaceitView
        view = FaceitView(self.owner_id)
        await self.show(interaction, view, view.content())


class LevelsChannelView(ConfigView):
    def content(self):
        return PanelContent(title='⚙️ Zmiany levelu → Kanał wysyłki',
                            description='Wybierz kanał grafik o zmianie levelu.')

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
        levels_config.update_config(channel_id=channel.id)
        view = FaceitLevelsView(self.owner_id)
        await self.show(interaction, view, view.content(f'Zapisano kanał <#{channel.id}>.'))

    @discord.ui.button(label='Wróć do zmian levelu', row=1)
    async def back(self, interaction, button):
        view = FaceitLevelsView(self.owner_id)
        await self.show(interaction, view, view.content())
