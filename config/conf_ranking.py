"""Activity ranking configuration: show the current state and reset it (with a confirmation step).

One reset for everything: voice time, messages and account levels (/level, /toplvl)."""
import time

import discord

from config import conf_levels_settings as levels_settings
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
        enabled = levels_settings.load_config()['enabled']
        self.announce.label = 'Wyłącz ogłoszenia awansów' if enabled else 'Włącz ogłoszenia awansów'
        self.announce.style = discord.ButtonStyle.secondary if enabled else discord.ButtonStyle.success

    def content(self, notice=None):
        people, messages, level_people, top_level, reset_label = _summary()
        content = PanelContent(title='⚙️ Ranking aktywności i poziomy',
                               description='Ranking czasu na kanałach głosowych i wiadomości (`/ranking`) '
                                           'oraz poziomy kont (`/level`, `/toplvl`).')
        content.add_field(name='Ranking', value=f'{people} osób w rankingu · {messages} wiadomości')
        content.add_field(name='Poziomy', value=f'{level_people} osób z XP · najwyższy LVL {top_level}')
        settings = levels_settings.load_config()
        content.add_field(name='Ogłoszenia awansów',
                          value='✅ Włączone' if settings['enabled'] else '❌ Wyłączone')
        content.add_field(name='Kanał awansów', value=f"<#{settings['channel_id']}>", action='channel')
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

    @discord.ui.button(label='Ogłoszenia awansów', row=0)
    async def announce(self, interaction, button):
        enabled = not levels_settings.load_config()['enabled']
        levels_settings.update_config(enabled=enabled)
        view = RankingView(self.owner_id, self.guild)
        await self.show(interaction, view, view.content(
            'Włączono ogłoszenia awansów.' if enabled else 'Wyłączono ogłoszenia awansów. Poziomy liczą się dalej.'))

    @discord.ui.button(label='Wybierz kanał awansów', style=discord.ButtonStyle.primary, row=0)
    async def channel(self, interaction, button):
        view = LevelsChannelView(self.owner_id, self.guild)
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


class LevelsChannelView(ConfigView):
    def __init__(self, owner_id, guild):
        super().__init__(owner_id)
        self.guild = guild

    def content(self):
        return PanelContent(title='⚙️ Poziomy → Kanał awansów',
                            description='Wybierz kanał, na który idą kartki awansów poziomów kont.')

    @discord.ui.select(cls=discord.ui.ChannelSelect,
                       channel_types=[discord.ChannelType.text, discord.ChannelType.news],
                       placeholder='Wybierz kanał awansów…')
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
        levels_settings.update_config(channel_id=channel.id)
        view = RankingView(self.owner_id, self.guild)
        await self.show(interaction, view, view.content(f'Zapisano kanał <#{channel.id}>.'))

    @discord.ui.button(label='Wróć do rankingu', row=1)
    async def back(self, interaction, button):
        view = RankingView(self.owner_id, self.guild)
        await self.show(interaction, view, view.content())
