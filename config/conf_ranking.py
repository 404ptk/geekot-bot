"""Activity ranking configuration: show the current state and reset it (with a confirmation step).

One reset for everything: voice time, messages and account levels (/level, /toplvl)."""
import time

import discord

from config.conf_panel import ConfigView, PanelContent


def _summary():
    from commands.fun import load_stats, ranking_reset_label
    from commands.levels import level_summary

    stats = load_stats()
    people = sum(1 for value in stats.values() if value.get("voice_time") or value.get("messages"))
    messages = sum(int(value.get("messages", 0)) for value in stats.values())
    level_people, top_level = level_summary()
    return people, messages, level_people, top_level, ranking_reset_label()


class RankingView(ConfigView):
    def __init__(self, owner_id, guild):
        super().__init__(owner_id)
        self.guild = guild

    def content(self, notice=None):
        people, messages, level_people, top_level, reset_label = _summary()
        content = PanelContent(title='⚙️ Ranking aktywności i poziomy',
                               description='Ranking czasu na kanałach głosowych i wiadomości (`/ranking`) '
                                           'oraz poziomy kont (`/level`, `/toplvl`).')
        content.add_field(name='Ranking', value=f'{people} osób w rankingu · {messages} wiadomości')
        content.add_field(name='Poziomy', value=f'{level_people} osób z XP · najwyższy LVL {top_level}')
        content.add_field(name='Reset', value=reset_label)
        if notice:
            content.add_field(name='Wynik', value=notice)
        content.set_footer(text='Reset zeruje czas głosowy, wiadomości i poziomy kont wszystkich osób. '
                                'Nie da się go cofnąć.')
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
        people, messages, level_people, top_level, _ = _summary()
        return PanelContent(title='⚠️ Na pewno zresetować ranking?',
                            description=f'Zostanie wyzerowany czas głosowy i wiadomości **{people} osób** '
                                        f'({messages} wiadomości), a **{level_people} osób** wróci do LVL 0 '
                                        f'(najwyższy poziom teraz: LVL {top_level}) i straci rangi. '
                                        'Tej operacji nie można cofnąć.')

    @discord.ui.button(label='Tak, resetuj', style=discord.ButtonStyle.danger, row=0)
    async def confirm(self, interaction, button):
        from commands.fun import ranking_reset_label, reset_discord_ranking

        now = time.time()
        ok = reset_discord_ranking(interaction.guild or self.guild, now)
        notice = (f'Ranking i poziomy kont wyzerowane. {ranking_reset_label(now)}.' if ok
                  else 'Nie udało się zapisać resetu. Spróbuj ponownie.')
        view = RankingView(self.owner_id, self.guild)
        await self.show(interaction, view, view.content(notice))

    @discord.ui.button(label='Anuluj', row=0)
    async def cancel(self, interaction, button):
        view = RankingView(self.owner_id, self.guild)
        await self.show(interaction, view, view.content('Anulowano, nic nie zostało zresetowane.'))
