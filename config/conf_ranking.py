"""Activity ranking configuration: show the current state and reset it (with a confirmation step)."""
import time

import discord

from config.conf_panel import ConfigView, PanelContent


def _summary():
    from commands.fun import load_stats, ranking_reset_label

    stats = load_stats()
    people = sum(1 for value in stats.values() if value.get("voice_time") or value.get("messages"))
    messages = sum(int(value.get("messages", 0)) for value in stats.values())
    return people, messages, ranking_reset_label()


class RankingView(ConfigView):
    def __init__(self, owner_id, guild):
        super().__init__(owner_id)
        self.guild = guild

    def content(self, notice=None):
        people, messages, reset_label = _summary()
        content = PanelContent(title='⚙️ Ranking aktywności',
                               description='Ranking czasu na kanałach głosowych i wiadomości (`/ranking`).')
        content.add_field(name='Stan', value=f'{people} osób w rankingu · {messages} wiadomości')
        content.add_field(name='Reset', value=reset_label)
        if notice:
            content.add_field(name='Wynik', value=notice)
        content.set_footer(text='Reset zeruje czas głosowy i wiadomości wszystkich osób. Nie da się go cofnąć.')
        return content

    @discord.ui.button(label='Zresetuj ranking', style=discord.ButtonStyle.danger, row=0)
    async def reset(self, interaction, button):
        view = RankingResetConfirmView(self.owner_id, self.guild)
        await self.show(interaction, view, view.content())

    @discord.ui.button(label='Wróć do konfiguracji', row=1)
    async def back(self, interaction, button):
        from config.conf_menu import ConfigHomeView
        view = ConfigHomeView(self.owner_id)
        await self.show(interaction, view, view.content())


class RankingResetConfirmView(ConfigView):
    def __init__(self, owner_id, guild):
        super().__init__(owner_id)
        self.guild = guild

    def content(self):
        people, messages, _ = _summary()
        return PanelContent(title='⚠️ Na pewno zresetować ranking?',
                            description=f'Zostanie wyzerowany czas głosowy i wiadomości **{people} osób** '
                                        f'({messages} wiadomości). Tej operacji nie można cofnąć.')

    @discord.ui.button(label='Tak, resetuj', style=discord.ButtonStyle.danger, row=0)
    async def confirm(self, interaction, button):
        from commands.fun import ranking_reset_label, reset_discord_ranking

        now = time.time()
        guild = interaction.guild or self.guild
        ok = reset_discord_ranking(guild, now)
        notice = (f'Ranking wyzerowany. {ranking_reset_label(now)}.' if ok
                  else 'Nie udało się zapisać resetu rankingu. Spróbuj ponownie.')
        view = RankingView(self.owner_id, self.guild)
        await self.show(interaction, view, view.content(notice))

    @discord.ui.button(label='Anuluj', row=0)
    async def cancel(self, interaction, button):
        view = RankingView(self.owner_id, self.guild)
        await self.show(interaction, view, view.content('Anulowano, ranking bez zmian.'))
