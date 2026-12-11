from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from core.models import CompanySettings, UserProfile
from proposals.models import NormPreset

User = get_user_model()

FIXED_USERS_DATA = [
    ('00', 'admin', '@Admin2026', True),
    ('01', 'Silvio', '@Silvio2026', False),
    ('02', 'Marcilene', '@Marcilene2026', False),
    ('03', 'Kauã', '@Kauã2026', False),
    ('04', 'Solange', '@Solange2026', False),
]


NORM_NBR_7199 = '- ABNT NBR 7199 - Vidros na Construção Civil – Projeto, execução e aplicações.'
NORM_NBR_10821 = '- ABNT NBR 10821 - Esquadrias externas para edificações.'
NORM_NBR_14697 = '- ABNT NBR 14697/2001 – Vidro Laminado.'

NORM_PRESETS_DATA = [
    (
        1,
        'fechamento_sacada',
        'Fechamento de Sacada',
        '\n'.join([
            '- ABNT NBR 16259 - Sistemas de envidraçamento de sacadas – Requisitos e métodos de ensaio.',
            NORM_NBR_7199,
            NORM_NBR_14697,
        ]),
    ),
    (
        2,
        'guarda_corpo',
        'Guarda-Corpo',
        '\n'.join([
            '- ABNT NBR 14718 - Guarda-corpos para edificação – Requisitos, procedimentos e métodos de ensaio.',
            NORM_NBR_7199,
            NORM_NBR_14697,
        ]),
    ),
    (
        3,
        'portas_janelas_externas',
        'Portas e Janelas Externas',
        '\n'.join([
            NORM_NBR_10821,
            NORM_NBR_7199,
        ]),
    ),
    (
        4,
        'portas_janelas_internas',
        'Portas e Janelas Internas',
        '\n'.join([
            NORM_NBR_10821,
            NORM_NBR_7199,
        ]),
    ),
    (
        5,
        'pele_de_vidro',
        'Pele de Vidro',
        '\n'.join([
            NORM_NBR_10821,
            NORM_NBR_7199,
            NORM_NBR_14697,
        ]),
    ),
    (
        6,
        'brise',
        'Brise',
        '\n'.join([
            NORM_NBR_10821,
        ]),
    ),
    (
        7,
        'box_banheiro',
        'Box de Banheiro',
        '\n'.join([
            '- ABNT NBR 14207 - Boxes de banheiro fabricados com vidros de segurança.',
            NORM_NBR_7199,
        ]),
    ),
    (
        8,
        'vidro_laminado',
        'Vidro Laminado',
        '\n'.join([
            NORM_NBR_14697,
        ]),
    ),
]


class Command(BaseCommand):
    help = 'Popula o Prumo.OS com configurações iniciais e pré-definições de normas ABNT.'

    def handle(self, *args, **options):
        CompanySettings.get_solo()

        for order, slug, name, norms_text in NORM_PRESETS_DATA:
            NormPreset.objects.update_or_create(
                slug=slug,
                defaults={
                    'name': name,
                    'norms_text': norms_text,
                    'order': order,
                },
            )

        for code, username, raw_password, is_admin in FIXED_USERS_DATA:
            user_obj, created = User.objects.get_or_create(
                username=username,
                defaults={
                    'is_staff': is_admin,
                    'is_superuser': is_admin,
                    'is_active': True,
                },
            )
            if created or not user_obj.has_usable_password():
                user_obj.set_password(raw_password)
                user_obj.save()
            UserProfile.objects.update_or_create(
                user=user_obj,
                defaults={'code': code},
            )

        self.stdout.write(self.style.SUCCESS('Seed do Prumo.OS executado com sucesso!'))
