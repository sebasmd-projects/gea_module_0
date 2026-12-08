# apps/project/specific/internal/code_gen/forms.py

from django import forms
from django.core.exceptions import ValidationError
from django.forms import inlineformset_factory
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .constants import (CERTIFIABLE_EXTENSIONS, HASH_B64_DEFAULT_LENGTH,
                        HASH_B64_MAX_LENGTH, HASH_B64_MIN_LENGTH,
                        MAX_UPLOAD_BYTES, RANDOM_CODE_DEFAULT_LENGTH,
                        RANDOM_CODE_MAX_LENGTH, RANDOM_CODE_MIN_LENGTH)
from .models import QRLogoModeChoices, StampLayoutModel, StampPlacementModel
from .services.codes import (add_one_year, default_document_title,
                             normalize_title)


QR_CONTENT_VERIFICATION = 'VERIFICATION'
QR_CONTENT_CODE = 'CODE'
QR_CONTENT_CUSTOM = 'CUSTOM'

QR_CONTENT_CHOICES = (
    (
        QR_CONTENT_VERIFICATION,
        _('URL of the certified public document')
    ),
    (QR_CONTENT_CUSTOM, _('Custom URL or text')),
    (QR_CONTENT_CODE, _('Composed text')),
)

#: Igual que el QR: el codigo de barras puede llevar el codigo compuesto en
#: "Code segments", o un texto propio que no depende de ningun segmento. Sin
#: esto, generar un barcode suelto obligaba a configurar segmentos que no
#: tenian nada que ver con lo que se queria imprimir.
BARCODE_CONTENT_COMPOSED = 'COMPOSED'
BARCODE_CONTENT_CUSTOM = 'CUSTOM'

BARCODE_CONTENT_CHOICES = (
    (BARCODE_CONTENT_COMPOSED, _('Composed text')),
    (BARCODE_CONTENT_CUSTOM, _('Custom text')),
)

#: Alias de los valores de `QRLogoModeChoices`, para no repetir la cadena
#: literal en cada comparacion de este modulo y de `views.py`.
QR_LOGO_DEFAULT = QRLogoModeChoices.DEFAULT
QR_LOGO_NONE = QRLogoModeChoices.NONE
QR_LOGO_CUSTOM = QRLogoModeChoices.CUSTOM

#: Solo existe en el formulario, no en el modelo: «el logo institucional del
#: emisor» se guarda como la imagen que es (`CUSTOM`, apuntando al mismo
#: fichero del emisor), porque lo que hace falta para volver a dibujar el QR
#: es la imagen, no de quien era.
QR_LOGO_ISSUER = 'ISSUER'

#: Los tres modos del logo del QR, en el orden en que se ofrecen. Se escriben
#: aqui y no se toman de `QRLogoModeChoices.choices` porque la pantalla es de
#: botones de radio y las etiquetas del modelo estan redactadas para un
#: desplegable.
QR_LOGO_CHOICES = (
    (QR_LOGO_ISSUER, _('Issuer institutional logo')),
    (QR_LOGO_CUSTOM, _('Custom image')),
    (QR_LOGO_DEFAULT, _('GEA institutional logo')),
    (QR_LOGO_NONE, _('No logo')),
)


def holder_label(user) -> str:
    """Como se nombra a un titular en la lista doble: nombre y usuario."""
    full_name = (user.get_full_name() or '').strip()
    return f'{full_name} ({user.username})' if full_name else user.username


#: Valor de `DocumentCertificateTypeChoices.GENERIC`, sin importar el modelo
#: al cargar el modulo (los imports de `certificates` van dentro de funciones).
DOCUMENT_TYPE_GENERIC = 'GENERIC'


class CodeGeneratorForm(forms.Form):
    """
    Generador de codigos y, opcionalmente, certificacion de un documento.

    Los checkboxes componen el codigo en el orden canonico:

        NIT · INICIALES · SECUENCIA · HASH · FECHA · ALEATORIO
    """

    # ------------------------------------------------------------------
    # Identificacion
    # ------------------------------------------------------------------
    reference = forms.CharField(
        label=_('Reference'),
        max_length=100,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control',
                'placeholder': _('e.g. AEGIS Special Edition'),
            }
        )
    )

    description = forms.CharField(
        label=_('Description'),
        required=False,
        widget=forms.Textarea(
            attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': _('Internal notes about this code'),
            }
        )
    )

    # ------------------------------------------------------------------
    # Segmentos del codigo
    # ------------------------------------------------------------------
    include_nit = forms.BooleanField(
        label=_('NIT'),
        required=False,
        help_text=_('Adds the tax ID of the firm at the beginning.')
    )

    include_initials = forms.BooleanField(
        label=_('Reference initials'),
        required=False,
        help_text=_(
            'Filled in from the reference when ticked; you can edit them.'
        )
    )

    initials = forms.CharField(
        label=_('Initials'),
        max_length=20,
        required=False,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control',
                'placeholder': _('Derived from the reference if left empty'),
            }
        )
    )

    include_sequence = forms.BooleanField(
        label=_('Automatic sequence'),
        required=False,
        # Por defecto se elige uno de los dos identificadores de plataforma
        # --secuencia o aleatorio--, y la secuencia es el que lleva el formato
        # de siempre (`ASE_00000042`).
        initial=True,
        help_text=_(
            'Non-consecutive and non-repeating sequence, reserved by the '
            'platform.'
        )
    )

    include_document_hash = forms.BooleanField(
        label=_('Add document hash'),
        required=False,
        help_text=_(
            'Requires uploading the document. The code carries the base64 '
            'fingerprint of the original file.'
        )
    )

    hash_fragment_length = forms.IntegerField(
        label=_('Hash characters'),
        required=False,
        initial=HASH_B64_DEFAULT_LENGTH,
        min_value=HASH_B64_MIN_LENGTH,
        max_value=HASH_B64_MAX_LENGTH,
        widget=forms.NumberInput(attrs={'class': 'form-control'})
    )

    include_date = forms.BooleanField(
        label=_('Date (DDMMYYYY)'),
        required=False,
    )

    include_random_code = forms.BooleanField(
        label=_('Add random code'),
        required=False,
    )

    #: Los identificadores unicos son tres: la secuencia automatica y el codigo
    #: aleatorio (los dos de la plataforma, redundantes entre si) y el hash del
    #: documento. Por defecto se elige **uno** de los dos de plataforma, y al
    #: certificar el hash se suma: «hash + (secuencia o aleatorio)». Llevar la
    #: secuencia *y* el aleatorio --los tres a la vez-- exige esta casilla. La
    #: regla vive en `clean()`: una que solo estuviera en el JS no seria una
    #: regla. El nombre del campo es el de antes (era «usar el hash y el
    #: aleatorio a la vez»); no es un modelo, asi que no hay migracion.
    allow_hash_and_random = forms.BooleanField(
        label=_('Allow several identifiers'),
        required=False,
        help_text=_(
            'By default the code carries one platform identifier (the '
            'automatic sequence or the random code), plus the document hash '
            'when certifying. Tick this to use the sequence and the random '
            'code together; with the date and the NIT as well, the code gets '
            'too long.'
        )
    )

    random_code_length = forms.IntegerField(
        label=_('Random code length'),
        required=False,
        initial=RANDOM_CODE_DEFAULT_LENGTH,
        min_value=RANDOM_CODE_MIN_LENGTH,
        max_value=RANDOM_CODE_MAX_LENGTH,
        widget=forms.NumberInput(attrs={'class': 'form-control'})
    )

    # ------------------------------------------------------------------
    # Simbolos
    # ------------------------------------------------------------------
    generate_barcode = forms.BooleanField(
        label=_('Add barcode (Code128)'),
        required=False,
        initial=True,
        help_text=_(
            'Only letters, digits, spaces and . _ - are allowed. URLs cannot '
            'be encoded in a barcode.'
        )
    )

    barcode_content = forms.ChoiceField(
        label=_('Barcode content'),
        required=False,
        choices=BARCODE_CONTENT_CHOICES,
        initial=BARCODE_CONTENT_COMPOSED,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'})
    )

    barcode_custom_value = forms.CharField(
        label=_('Custom barcode text'),
        required=False,
        max_length=80,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control',
                'placeholder': _('Text to encode, without segments'),
            }
        )
    )

    generate_qr = forms.BooleanField(
        label=_('Add QR code'),
        required=False,
        initial=True
    )

    qr_content = forms.ChoiceField(
        label=_('QR content'),
        required=False,
        choices=QR_CONTENT_CHOICES,
        initial=QR_CONTENT_VERIFICATION,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'})
    )

    qr_custom_value = forms.CharField(
        label=_('Custom QR content'),
        required=False,
        max_length=900,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control',
                'placeholder': 'https://...',
            }
        )
    )

    # ------------------------------------------------------------------
    # Logo del QR
    # ------------------------------------------------------------------
    qr_logo_mode = forms.ChoiceField(
        label=_('QR logo'),
        required=False,
        choices=QR_LOGO_CHOICES,
        initial=QRLogoModeChoices.DEFAULT,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )

    #: Cual de los logos del emisor elegido. Va en un campo oculto que
    #: `code_generator_logos.js` rellena con las miniaturas; el servidor
    #: comprueba que sea del emisor elegido (`clean()`), no el JS.
    qr_logo_issuer_logo = forms.ModelChoiceField(
        label=_('Issuer logo'),
        required=False,
        queryset=None,
        widget=forms.HiddenInput(),
    )

    qr_logo_image = forms.ImageField(
        label=_('Custom logo image'),
        required=False,
        widget=forms.ClearableFileInput(attrs={'class': 'form-control'}),
        help_text=_('Used only with "Custom image" above.')
    )

    # ------------------------------------------------------------------
    # Certificacion del documento
    # ------------------------------------------------------------------
    source_file = forms.FileField(
        label=_('Original document (without codes)'),
        required=False,
        widget=forms.ClearableFileInput(
            attrs={
                'class': 'form-control',
                'accept': ','.join(CERTIFIABLE_EXTENSIONS),
            }
        ),
        # El texto de ayuda se interpola en __init__: hacerlo aqui evaluaria
        # la cadena perezosa en el idioma activo al importar el modulo, que
        # no es el del usuario.
    )

    certify_document = forms.BooleanField(
        label=_('Certify this document'),
        required=False,
        help_text=_(
            'Embeds the codes in the PDF, computes its fingerprints and issues '
            'the distributable digital copy.'
        )
    )

    document_title = forms.CharField(
        label=_('Document title'),
        max_length=200,
        required=False,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control',
                'placeholder': _('reference-short-file-name'),
            }
        ),
        help_text=_(
            'Optional. If left empty, "reference-short-file-name" is used.'
        )
    )

    certificate_type = forms.ChoiceField(
        label=_('Certificate type'),
        required=False,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'})
    )

    #: Solo para un documento generico: es quien lo emitio, y sale impreso en
    #: la pagina publica ("Emitido por"). Se guarda el slug, no una clave
    #: ajena (`DocumentVerificationModel.external_issuer`).
    external_issuer = forms.ModelChoiceField(
        label=_('External issuer'),
        required=False,
        queryset=None,
        to_field_name='slug',
        empty_label=_('No external issuer'),
        widget=forms.Select(attrs={'class': 'form-select'}),
        help_text=_(
            'Optional. Shown on the public page as "Issued by".'
        )
    )

    #: Para quien se emite. Opcional y puede ser mas de uno: hay certificados
    #: institucionales que no son de nadie en particular, y exigirlo obligaria
    #: a inventarse un titular para emitirlos; y hay organizaciones con varios
    #: integrantes, ninguno "el" titular por encima de los demas. Puestos, le
    #: dejan ver **este** certificado en su historial, en solo lectura; vacio,
    #: el certificado sigue siendo solo del operador. Ver `code_gen/access.py`.
    holders = forms.ModelMultipleChoiceField(
        label=_('Issued for (holders)'),
        required=False,
        # Se rellena en `__init__`: un queryset evaluado aqui se resolveria al
        # importar el modulo y se quedaria con la lista de usuarios de ese
        # momento.
        queryset=None,
        # El `<select>` no se ve: es lo que viaja en el envio. La lista doble
        # la pinta `holders_picker.js` encima, y busca por el servidor en vez
        # de volcar todas las cuentas en el HTML.
        widget=forms.SelectMultiple(attrs={'hidden': True}),
        help_text=_(
            'The users this certificate is for. They will see it in their '
            'own history, read-only.'
        )
    )

    stamp_layout = forms.ModelChoiceField(
        label=_('Stamp layout'),
        required=False,
        queryset=StampLayoutModel.objects.filter(is_active=True),
        empty_label=_('Default layout'),
        widget=forms.Select(attrs={'class': 'form-select'})
    )

    #: Las etiquetas son las de esta pantalla; el `verbose_name` del modelo
    #: (`issued_at`, `expires_at`) no se toca: cambiarlo pide una migracion y
    #: se ve en el admin y en otros sitios. El formato es el ISO a proposito:
    #: un `<input type="date">` rechaza cualquier otro.
    issued_at = forms.DateField(
        label=_('Issue date'),
        required=False,
        initial=timezone.localdate,
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={'class': 'form-control', 'type': 'date'}
        )
    )

    #: Un anio despues de la emision, y editable: `code_generator_dates.js`
    #: lo recalcula mientras nadie lo haya tocado a mano, y el servidor aplica
    #: la misma regla si llega vacio (`clean()`).
    expires_at = forms.DateField(
        label=_('Expiry date'),
        required=False,
        initial=lambda: add_one_year(timezone.localdate()),
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={'class': 'form-control', 'type': 'date'}
        ),
        help_text=_(
            'One year after the issue date unless you change it.'
        )
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        from apps.project.specific.documents.certificates.models import \
            DocumentCertificateTypeChoices

        self.fields['certificate_type'].choices = (
            DocumentCertificateTypeChoices.choices
        )
        self.fields['certificate_type'].initial = (
            DocumentCertificateTypeChoices.AEGIS
        )

        self.fields['source_file'].help_text = (
            _('Accepted formats: %(formats)s.')
            % {'formats': ', '.join(CERTIFIABLE_EXTENSIONS)}
        )

        # Solo cuentas activas: emitir un certificado a nombre de alguien dado
        # de baja lo deja sin quien lo vea, que es peor que no ponerle titular.
        from apps.project.common.users.models import UserModel

        self.fields['holders'].queryset = (
            UserModel.objects
            .filter(is_active=True)
            .order_by('username')
        )

        # El queryset de arriba valida; no se vuelca entero en el HTML. Al
        # widget solo le llegan los ya elegidos --los que vuelven tras un error
        # del servidor--, que es lo que la lista doble necesita para pintarse.
        chosen = []

        if self.is_bound:
            getlist = getattr(self.data, 'getlist', None)
            chosen = (
                getlist('holders') if getlist
                else list(self.data.get('holders') or [])
            )

        selected = []

        if chosen:
            try:
                selected = list(
                    self.fields['holders'].queryset.filter(pk__in=chosen)
                )
            except (ValueError, ValidationError):
                selected = []

        self.fields['holders'].widget.choices = [
            (str(user.pk), holder_label(user)) for user in selected
        ]

        from apps.project.specific.documents.certificates.models import \
            ExternalIssuerModel

        self.fields['external_issuer'].queryset = (
            ExternalIssuerModel.objects.filter(is_active=True)
            .order_by('name')
        )

        from apps.project.specific.documents.certificates.models import \
            ExternalIssuerLogoModel

        self.fields['qr_logo_issuer_logo'].queryset = (
            ExternalIssuerLogoModel.objects.filter(is_active=True)
        )

        # Que es y donde se ve: sale impreso en la pagina publica de
        # verificacion, asi que no es una etiqueta interna.
        self.fields['certificate_type'].help_text = _(
            'What kind of document this is. It is shown on the public '
            'verification page, under the document title. Use "Asset '
            'Certificate (AEGIS)" for the certificates of a summary of assets, '
            'and "Generic Document" for anything else.'
        )

    # ------------------------------------------------------------------
    # Validacion
    # ------------------------------------------------------------------
    def clean_reference(self):
        # El servidor es la fuente de verdad de la normalizacion; el JS la
        # refleja (`code_generator_normalize.js`).
        return normalize_title(self.cleaned_data.get('reference'))

    def clean_document_title(self):
        return normalize_title(self.cleaned_data.get('document_title'))

    def clean_source_file(self):
        uploaded = self.cleaned_data.get('source_file')

        if not uploaded:
            return uploaded

        name = (uploaded.name or '').lower()

        if not name.endswith(CERTIFIABLE_EXTENSIONS):
            raise ValidationError(
                _('Only these formats can be certified: %(formats)s.')
                % {'formats': ', '.join(CERTIFIABLE_EXTENSIONS)}
            )

        if uploaded.size > MAX_UPLOAD_BYTES:
            raise ValidationError(
                _('The file is too large. The maximum is %(size)s MB.')
                % {'size': MAX_UPLOAD_BYTES // (1024 * 1024)}
            )

        return uploaded

    def clean(self):
        cleaned = super().clean()

        source_file = cleaned.get('source_file')

        if cleaned.get('include_document_hash') and not source_file:
            self.add_error(
                'source_file',
                _('Upload the document to include its hash in the code.')
            )

        if cleaned.get('certify_document'):
            if not source_file:
                self.add_error(
                    'source_file',
                    _('Upload the document you want to certify.')
                )

            if not cleaned.get('document_title'):
                cleaned['document_title'] = default_document_title(
                    cleaned.get('reference', ''),
                    getattr(source_file, 'name', ''),
                )

            if not cleaned.get('certificate_type'):
                cleaned['certificate_type'] = (
                    self.fields['certificate_type'].initial
                )

            if not cleaned.get('issued_at'):
                cleaned['issued_at'] = timezone.localdate()

        # Un anio despues de la emision, si no se puso otra cosa.
        issued_at = cleaned.get('issued_at')
        expires_at = cleaned.get('expires_at')

        if issued_at and not expires_at and 'expires_at' not in self.errors:
            cleaned['expires_at'] = add_one_year(issued_at)
        elif issued_at and expires_at and expires_at < issued_at:
            self.add_error(
                'expires_at',
                _('The expiry date cannot be before the issue date.')
            )

        # Los dos identificadores de la plataforma son redundantes entre si:
        # uno solo salvo que se pida expresamente. El hash del documento es
        # aparte, y se suma a uno de ellos.
        if (
            cleaned.get('include_sequence')
            and cleaned.get('include_random_code')
            and not cleaned.get('allow_hash_and_random')
        ):
            self.add_error(
                'include_random_code',
                _(
                    'The automatic sequence and the random code do the same '
                    'job: choose one, or tick "Allow several identifiers".'
                )
            )

        if (
            cleaned.get('external_issuer')
            and cleaned.get('certificate_type') != DOCUMENT_TYPE_GENERIC
        ):
            self.add_error(
                'external_issuer',
                _('Only a generic document can carry an external issuer.')
            )

        if not cleaned.get('generate_barcode') and not cleaned.get('generate_qr'):
            # Del campo, no del formulario: asi el paso de simbolos es el que
            # se abre cuando el servidor devuelve este error.
            self.add_error(
                'generate_barcode',
                _('Select at least one symbol to generate: barcode or QR.')
            )

        if cleaned.get('generate_barcode'):
            barcode_content = (
                cleaned.get('barcode_content') or BARCODE_CONTENT_COMPOSED
            )

            # Certificar siempre estampa el codigo institucional compuesto:
            # es el que lleva el NIT, la secuencia autonoma y el hash del
            # original, y el registro de certificacion lo da por hecho. Un
            # texto libre en el barcode de un certificado dejaria el codigo
            # impreso sin relacion con lo que el resto del sistema registra.
            if barcode_content == BARCODE_CONTENT_CUSTOM:
                if cleaned.get('certify_document'):
                    self.add_error(
                        'barcode_content',
                        _(
                            'A certified document always carries the composed '
                            'code (Code segments), not a custom barcode text.'
                        )
                    )
                elif not cleaned.get('barcode_custom_value'):
                    self.add_error(
                        'barcode_custom_value',
                        _('Enter the text to encode in the barcode.')
                    )

        if cleaned.get('generate_qr'):
            qr_content = cleaned.get('qr_content') or QR_CONTENT_VERIFICATION

            if qr_content == QR_CONTENT_CUSTOM and not cleaned.get('qr_custom_value'):
                self.add_error(
                    'qr_custom_value',
                    _('Enter the content for the QR code.')
                )

            if qr_content == QR_CONTENT_VERIFICATION and not cleaned.get('certify_document'):
                self.add_error(
                    'qr_content',
                    _(
                        'The public verification URL only exists once the '
                        'document is certified. Certify the document or choose '
                        'another QR content.'
                    )
                )

        qr_logo_mode = cleaned.get('qr_logo_mode') or QR_LOGO_DEFAULT

        if qr_logo_mode == QR_LOGO_ISSUER:
            self._clean_issuer_logo(cleaned)

        if (
            cleaned.get('generate_qr')
            and qr_logo_mode == QR_LOGO_CUSTOM
            and not cleaned.get('qr_logo_image')
        ):
            self.add_error(
                'qr_logo_image',
                _('Upload the image to use as the QR logo.')
            )

        return cleaned

    def _clean_issuer_logo(self, cleaned):
        """
        «Logo institucional del emisor»: solo con un emisor elegido, y el logo
        tiene que ser **de ese emisor**. Sin logo elegido se usa el que
        resuelve el modelo (el predeterminado o el ultimo subido).
        """
        issuer = cleaned.get('external_issuer')

        if (
            not cleaned.get('certify_document')
            or cleaned.get('certificate_type') != DOCUMENT_TYPE_GENERIC
            or not issuer
        ):
            self.add_error(
                'qr_logo_mode',
                _('The issuer logo needs a generic certified document with an '
                  'external issuer.')
            )
            return

        logo = cleaned.get('qr_logo_issuer_logo')

        if logo is None:
            logo = issuer.resolved_qr_logo()

            if logo is None:
                self.add_error(
                    'qr_logo_issuer_logo',
                    _('This issuer has no logos yet. Upload one or choose '
                      'another QR logo.')
                )
                return
        elif logo.issuer_id != issuer.pk:
            self.add_error(
                'qr_logo_issuer_logo',
                _('That logo does not belong to the chosen issuer.')
            )
            return

        cleaned['qr_logo_issuer_logo'] = logo


class StampLayoutForm(forms.ModelForm):
    """Edicion de una disposicion de estampado desde el dashboard."""

    class Meta:
        model = StampLayoutModel
        fields = ('name', 'description', 'is_default', 'is_active')
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(
                attrs={'class': 'form-control', 'rows': 2}
            ),
            'is_default': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}
            ),
            'is_active': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}
            ),
        }


class StampPlacementForm(forms.ModelForm):
    """Una posicion dentro de la disposicion."""

    class Meta:
        model = StampPlacementModel
        fields = (
            'kind',
            'page_selector',
            'page_numbers',
            'anchor',
            'offset_x',
            'offset_y',
            'width',
            'height',
            'opacity',
            'is_active',
        )
        widgets = {
            'kind': forms.Select(attrs={'class': 'form-select form-select-sm'}),
            'page_selector': forms.Select(
                attrs={'class': 'form-select form-select-sm'}
            ),
            'page_numbers': forms.TextInput(
                attrs={'class': 'form-control form-control-sm',
                       'placeholder': '1, 3'}
            ),
            'anchor': forms.Select(
                attrs={'class': 'form-select form-select-sm'}
            ),
            'offset_x': forms.NumberInput(
                attrs={'class': 'form-control form-control-sm', 'step': '0.5'}
            ),
            'offset_y': forms.NumberInput(
                attrs={'class': 'form-control form-control-sm', 'step': '0.5'}
            ),
            'width': forms.NumberInput(
                attrs={'class': 'form-control form-control-sm', 'step': '0.5'}
            ),
            'height': forms.NumberInput(
                attrs={'class': 'form-control form-control-sm', 'step': '0.5'}
            ),
            'opacity': forms.NumberInput(
                attrs={'class': 'form-control form-control-sm',
                       'step': '0.05', 'min': '0.05', 'max': '1'}
            ),
            'is_active': forms.CheckboxInput(
                attrs={'class': 'form-check-input'}
            ),
        }


StampPlacementFormSet = inlineformset_factory(
    StampLayoutModel,
    StampPlacementModel,
    form=StampPlacementForm,
    fk_name='layout',
    extra=1,
    can_delete=True,
)


class AegisSummaryForm(forms.ModelForm):
    """
    Alta de un resumen AEGIS fuera del admin.

    Solo pide lo que hace falta para empezar a componerla: el resto -- codigo
    publico, secuencia, sello, documento resumen -- lo pone la plataforma, y
    los miembros se eligen ya en el compositor.
    """

    class Meta:
        from apps.project.specific.documents.certificates.models import \
            AegisSummaryModel

        model = AegisSummaryModel
        fields = ('title', 'asset', 'asset_label', 'issued_at')
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control'}),
            'asset_label': forms.TextInput(attrs={'class': 'form-control'}),
            'issued_at': forms.DateInput(
                attrs={'class': 'form-control', 'type': 'date'}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        from apps.project.specific.assets_management.assets.models import \
            AssetModel

        self.fields['asset'].queryset = (
            AssetModel.objects
            .filter(is_active=True)
            .select_related('asset_name', 'category')
            .order_by('asset_name__es_name')
        )
        self.fields['asset'].required = False
        self.fields['asset'].empty_label = _('— none —')

        # El catalogo es largo: sin buscador no se encuentra nada.
        self.fields['asset'].widget.attrs.update({
            'class': 'form-select',
            'data-searchable': '1',
            'data-search-placeholder': _('Search asset…'),
            'data-search-empty': _('No asset matches.'),
        })

        self.fields['title'].help_text = _(
            'How this summary is identified internally, e.g. "AEGIS summary - '
            'Zimbabwe gold micro-ingots".'
        )
        self.fields['asset_label'].help_text = _(
            'Optional. Readable name printed on the summary. The binding is '
            'made through the asset UUID, never through this text.'
        )
        self.fields['issued_at'].help_text = _(
            'Issue date printed on the summary document.'
        )

    def clean(self):
        cleaned = super().clean()

        # Si se eligio un activo y no se escribio etiqueta, se rellena sola:
        # es solo un texto legible, el vinculo real va por el UUID.
        asset = cleaned.get('asset')

        if asset and not (cleaned.get('asset_label') or '').strip():
            cleaned['asset_label'] = str(asset)[:200]

        return cleaned


class ExternalIssuerQuickForm(forms.ModelForm):
    """
    Alta rapida de un emisor externo desde el generador.

    Solo lo que hace falta para poder elegirlo: nombre, slug, tipo y correo.
    **Nunca la clave**, que se genera en el admin (`ExternalIssuerAdminForm`).
    Valida con las reglas del modelo, que son las mismas del admin: slug unico,
    y `clean()` del modelo.
    """

    class Meta:
        from apps.project.specific.documents.certificates.models import \
            ExternalIssuerModel

        model = ExternalIssuerModel
        fields = ('name', 'slug', 'kind', 'contact_email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # Sin tipo se queda en el del modelo (tercero): es lo menos privilegiado.
        self.fields['kind'].required = False

    def clean_kind(self):
        return self.cleaned_data.get('kind') or self._meta.model._meta.get_field(
            'kind').get_default()
