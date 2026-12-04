"""/cytat configuration: card style (klasyk / plakat)."""
import discord

from config.conf_panel import ConfigView, PanelContent
from config import conf_quotes_settings as quotes_config


class QuotesView(ConfigView):
    def __init__(self, owner_id):
        super().__init__(owner_id)
        style = quotes_config.load_config()['style']
        for button, key in ((self.classic, 'klasyk'), (self.poster, 'plakat')):
            button.style = discord.ButtonStyle.success if style == key else discord.ButtonStyle.secondary

    def content(self, notice=None):
        from commands.quote import load_quotes

        style = quotes_config.load_config()['style']
        content = PanelContent(title='⚙️ Cytaty',
                               description='Zapisywanie: reakcja 📌 pod wiadomością albo PPM → Aplikacje → '
                                           'Zapisz cytat. `/cytat [osoba]` wysyła losowy cytat jako grafikę.')
        content.add_field(name='Styl grafiki', value=f"**{quotes_config.STYLES[style]}**")
        content.add_field(name='Zapisane cytaty', value=str(len(load_quotes())))
        if notice:
            content.add_field(name='Wynik', value=notice)
        return content

    async def _set(self, interaction, style):
        quotes_config.update_config(style=style)
        view = QuotesView(self.owner_id)
        await self.show(interaction, view, view.content(f'Ustawiono styl **{quotes_config.STYLES[style]}**.'))

    @discord.ui.button(label='Klasyk', row=0)
    async def classic(self, interaction, button):
        await self._set(interaction, 'klasyk')

    @discord.ui.button(label='Plakat', row=0)
    async def poster(self, interaction, button):
        await self._set(interaction, 'plakat')

    @discord.ui.button(label='Wróć do konfiguracji', row=1)
    async def back(self, interaction, button):
        from config.conf_menu import ConfigHomeView
        view = ConfigHomeView(self.owner_id)
        await self.show(interaction, view, view.content())
