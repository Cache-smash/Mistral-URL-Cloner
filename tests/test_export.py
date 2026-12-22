from ebay_export import SITE_HEADER, format_relationship_details, seller_hub_csv_rows
from models import ClonedProduct, FitmentRow, ImageAsset


def make_product():
    return ClonedProduct(
        source_site="ebay",
        source_url="https://www.ebay.com/itm/123456789012",
        brand="Dorman",
        mpn="90451",
        upc="00343012345",
        epid="epid-123",
        category_id="00412",
        title="Dorman Brake Pad 90451 Fits Chevrolet C10 1978",
        description_html="<p>Clean description</p>",
        specifics={
            "Brand": ["Dorman"],
            "Manufacturer Part Number": ["90451"],
            "Interchange Part Number": ["123456", "789012"],
        },
        fitment=[FitmentRow(year="1978", make="Chevrolet", model="C10", trim="Custom", engine="350ci")],
        images=[
            ImageAsset(index=1, source_url="https://example.com/1.jpg", ebay_url="https://i.ebayimg.com/1.jpg"),
            ImageAsset(index=2, source_url="https://example.com/2.jpg", ebay_url="https://i.ebayimg.com/2.jpg"),
        ],
        sku="Dorman-90451_01",
        price=19.99,
    )


def test_seller_hub_rows_structure():
    rows = seller_hub_csv_rows([make_product()], {"postal_code": "28739"})
    assert rows[0] == [SITE_HEADER]
    header = rows[1]
    assert "C:Brand" in header
    assert "C:Interchange Part Number" in header
    assert "P:EPID" in header
    assert "P:UPC" in header

    parent = dict(zip(header, rows[2]))
    assert parent["Action"] == "Add"
    assert parent["CustomLabel"] == "Dorman-90451_01"
    assert parent["Category"] == "00412"
    assert parent["P:UPC"] == "00343012345"
    assert parent["PicURL"] == "https://i.ebayimg.com/1.jpg|https://i.ebayimg.com/2.jpg"
    assert parent["C:Interchange Part Number"] == "123456|789012"
    assert parent["Relationship"] == ""

    child = dict(zip(header, rows[3]))
    assert child["Action"] == ""
    assert child["CustomLabel"] == ""
    assert child["Relationship"] == "Compatibility"
    assert child["RelationshipDetails"] == "Year=1978|Make=Chevrolet|Model=C10|Trim=Custom|Engine=350ci"


def test_relationship_details_sanitizes_delimiters():
    fit = FitmentRow(year="1978", make="Chevy|Ford", model="C=10", notes="a|b=c")
    assert format_relationship_details(fit) == "Year=1978|Make=Chevy Ford|Model=C 10|Notes=a b c"
