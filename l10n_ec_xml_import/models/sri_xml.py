"""Parse SRI ``factura`` (01) and ``comprobanteRetencion`` (07) XML documents.

Implements a standalone parser for the public SRI Ecuador electronic voucher
schema (Ficha Técnica de Comprobantes Electrónicos). It accepts either a bare
signed document or an ``<autorizacion>`` response wrapper containing
``<comprobante>`` (CDATA text or embedded XML element) and returns plain Python
dictionaries for the import wizard.

No Odoo ORM calls occur here: malformed structures, unsupported document types,
missing required elements, or invalid numeric values raise ``ValueError`` with
a lazy-translated message so the wizard can convert them into ``UserError``
before any database writes.
"""

import math
import xml.etree.ElementTree as ET

from odoo.tools import LazyTranslate

# Pure-Python parser without Odoo environment; messages are lazy-translated via _lt
# and evaluated with self.env._() in the wizard.
# pylint: disable=prefer-env-translation
_lt = LazyTranslate(__name__, default_lang="en_US")


def _text(element):
    return element.text.strip() if element is not None and element.text else ""


def _parse_float(element, field_name, *, required=True):
    """Parse an SRI decimal field; fail loudly on invalid or missing values."""
    if element is None:
        if required:
            raise ValueError(
                _lt(
                    "The SRI XML is missing numeric field '%(field)s'.",
                    field=field_name,
                )
            )
        return 0.0
    raw = _text(element)
    if not raw:
        if required:
            raise ValueError(
                _lt(
                    "The SRI XML has an empty numeric value for '%(field)s'.",
                    field=field_name,
                )
            )
        return 0.0
    normalized = raw.replace(",", ".")
    try:
        value = float(normalized)
    except ValueError as exc:
        raise ValueError(
            _lt(
                "Invalid numeric value '%(value)s' for '%(field)s' in SRI XML.",
                value=raw,
                field=field_name,
            )
        ) from exc
    if not math.isfinite(value):
        raise ValueError(
            _lt(
                "Invalid numeric value '%(value)s' for '%(field)s' in SRI XML.",
                value=raw,
                field=field_name,
            )
        )
    return value


def _extract_document_number(trib):
    estab = _text(trib.find("estab"))
    pto_emi = _text(trib.find("ptoEmi"))
    secuencial = _text(trib.find("secuencial"))
    if not (estab and pto_emi and secuencial):
        return ""
    return f"{estab}-{pto_emi}-{secuencial}"


def _unwrap_autorizacion(root):
    """Unwrap an SRI ``<autorizacion>`` wrapper into ``(document, auth)``."""
    auth = {
        "estado": _text(root.find("estado")),
        "numero_autorizacion": _text(root.find("numeroAutorizacion")),
        "fecha_autorizacion": _text(root.find("fechaAutorizacion")),
        "ambiente": _text(root.find("ambiente")),
    }
    comp = root.find("comprobante")
    if comp is None:
        raise ValueError(_lt("SRI autorizacion envelope carries no <comprobante>."))
    inner_xml = (comp.text or "").strip()
    if inner_xml.startswith("<"):
        try:
            return ET.fromstring(inner_xml.encode("utf-8")), auth
        except ET.ParseError as exc:
            raise ValueError(
                _lt(
                    "The SRI XML <comprobante> cannot be parsed: %(error)s",
                    error=str(exc),
                )
            ) from exc
    children = [child for child in comp if isinstance(child.tag, str)]
    if len(children) != 1:
        raise ValueError(
            _lt("SRI autorizacion <comprobante> carries no single document.")
        )
    return children[0], auth


def parse_sri_xml(xml_text):
    """Parse a bare SRI document or an ``<autorizacion>`` wrapper.

    :param str xml_text: Raw UTF-8 XML content of a ``factura`` (01),
        ``comprobanteRetencion`` (07), or ``<autorizacion>`` wrapper.
    :return: Dictionary with ``kind`` (``'factura'`` or ``'retencion'``),
        ``number``, ``emisor_ruc``, ``emisor_name``, ``clave_acceso``,
        ``issue_date`` (``DD/MM/YYYY``), and ``autorizacion`` (dict or ``None``).
        Facturas include ``currency``, ``total``, ``taxes``, and ``lines``;
        retenciones include ``fiscal_period`` and ``docs``.
    :raises ValueError: On empty/malformed XML, unsupported root tags, missing
        required fields, or invalid numeric values.
    """
    if not (xml_text or "").strip():
        raise ValueError(_lt("The SRI XML is empty."))
    try:
        root = ET.fromstring(xml_text.encode("utf-8"))
    except ET.ParseError as exc:
        raise ValueError(
            _lt("The SRI XML cannot be parsed: %(error)s", error=str(exc))
        ) from exc
    auth = None
    if root.tag == "autorizacion":
        root, auth = _unwrap_autorizacion(root)
    if root.tag == "factura":
        return _parse_factura(root, auth)
    if root.tag == "comprobanteRetencion":
        return _parse_retencion(root, auth)
    raise ValueError(
        _lt(
            "Only supplier facturas (01) and customer retenciones (07) "
            "can be imported, got '%(tag)s'.",
            tag=root.tag,
        )
    )


def _parse_factura(root, auth):
    trib = root.find("infoTributaria")
    info = root.find("infoFactura")
    if trib is None or info is None:
        raise ValueError(_lt("The supplier factura carries no tax or header block."))
    number = _extract_document_number(trib)
    if not number:
        raise ValueError(_lt("The supplier XML carries no document number."))
    emisor_ruc = _text(trib.find("ruc"))
    if not emisor_ruc:
        raise ValueError(_lt("The supplier XML carries no emisor RUC."))
    clave = _text(trib.find("claveAcceso"))
    if not clave:
        raise ValueError(
            _lt(
                "The supplier XML carries no clave de acceso "
                "(offline doubles as auth number)."
            )
        )
    lines = [_parse_line(line) for line in root.findall("detalles/detalle")]
    if not lines:
        raise ValueError(_lt("The supplier XML carries no detail lines."))
    if root.findall("reembolsos/reembolsoDetalle"):
        raise ValueError(_lt("Supplier facturas with reembolsos need the manual path."))
    return {
        "kind": "factura",
        "number": number,
        "emisor_ruc": emisor_ruc,
        "emisor_name": _text(trib.find("razonSocial")),
        "clave_acceso": clave,
        "issue_date": _text(info.find("fechaEmision")),
        "currency": _text(info.find("moneda")),
        "total": _parse_float(info.find("importeTotal"), "importeTotal"),
        "taxes": [
            {
                "code": _text(row.find("codigo")),
                "rate_code": _text(row.find("codigoPorcentaje")),
                "base": _parse_float(row.find("baseImponible"), "baseImponible"),
                "value": _parse_float(row.find("valor"), "valor"),
            }
            for row in info.findall("totalConImpuestos/totalImpuesto")
        ],
        "lines": lines,
        "autorizacion": auth,
    }


def _parse_retencion(root, auth):
    trib = root.find("infoTributaria")
    info = root.find("infoCompRetencion")
    if trib is None or info is None:
        raise ValueError(_lt("The customer retencion carries no tax or header block."))
    number = _extract_document_number(trib)
    if not number:
        raise ValueError(_lt("The customer retencion carries no document number."))
    emisor_ruc = _text(trib.find("ruc"))
    if not emisor_ruc:
        raise ValueError(_lt("The customer retencion carries no emisor RUC."))
    clave = _text(trib.find("claveAcceso"))
    if not clave:
        raise ValueError(
            _lt(
                "The customer retencion carries no clave de acceso "
                "(offline doubles as auth number)."
            )
        )
    docs = [_parse_sustento(doc) for doc in root.findall("docsSustento/docSustento")]
    if not docs:
        raise ValueError(_lt("The customer retencion carries no sustento documents."))
    return {
        "kind": "retencion",
        "number": number,
        "emisor_ruc": emisor_ruc,
        "emisor_name": _text(trib.find("razonSocial")),
        "clave_acceso": clave,
        "issue_date": _text(info.find("fechaEmision")),
        "fiscal_period": _text(info.find("periodoFiscal")),
        "docs": docs,
        "autorizacion": auth,
    }


def _parse_sustento(doc):
    number = _text(doc.find("numDocSustento"))
    if not number:
        raise ValueError(
            _lt("The customer retencion has a sustento without document number.")
        )
    withholdings = [
        {
            "code": _text(row.find("codigo")),
            "withholding_code": _text(row.find("codigoRetencion")),
            "base": _parse_float(row.find("baseImponible"), "baseImponible"),
            "rate": _parse_float(row.find("porcentajeRetener"), "porcentajeRetener"),
            "value": _parse_float(row.find("valorRetenido"), "valorRetenido"),
        }
        for row in doc.findall("retenciones/retencion")
    ]
    if not withholdings:
        raise ValueError(
            _lt(
                "The customer retencion sustento '%(number)s' carries no retenciones.",
                number=number,
            )
        )
    return {
        "doc_code": _text(doc.find("codDocSustento")),
        "doc_number": number,
        "doc_issue_date": _text(doc.find("fechaEmisionDocSustento")),
        "withholdings": withholdings,
    }


def _parse_line(line):
    return {
        "code": _text(line.find("codigoPrincipal")),
        "description": _text(line.find("descripcion")),
        "qty": _parse_float(line.find("cantidad"), "cantidad"),
        "unit_price": _parse_float(line.find("precioUnitario"), "precioUnitario"),
        "discount": _parse_float(line.find("descuento"), "descuento", required=False),
        "total": _parse_float(
            line.find("precioTotalSinImpuesto"), "precioTotalSinImpuesto"
        ),
        "taxes": [
            {
                "code": _text(tax.find("codigo")),
                "rate_code": _text(tax.find("codigoPorcentaje")),
                "rate": _parse_float(tax.find("tarifa"), "tarifa"),
                "base": _parse_float(tax.find("baseImponible"), "baseImponible"),
                "value": _parse_float(tax.find("valor"), "valor"),
            }
            for tax in line.findall("impuestos/impuesto")
        ],
    }
