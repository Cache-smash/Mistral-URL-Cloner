from enrichment import generate_description_html, generate_title, normalize_fitment
from models import ClonedProduct, FitmentRow


def test_normalize_fitment_expands_years_and_aliases():
    rows = normalize_fitment([FitmentRow(year="1968-1970", make="Chevy", model="C10")])
    assert [row.year for row in rows] == ["1968", "1969", "1970"]
    assert all(row.make == "Chevrolet" for row in rows)


def test_generate_title_is_bounded():
    product = ClonedProduct(
        brand="Dorman",
        mpn="90451",
        raw_title="A very long competitor title " * 10,
        fitment=[FitmentRow(year="1978", make="Chevrolet", model="C10")],
    )
    title = generate_title(product)
    assert len(title) <= 80
    assert "Dorman" in title
    assert "90451" in title


def test_description_omits_fitment_when_empty():
    product = ClonedProduct(brand="Dorman", mpn="90451", specifics={"Brand": ["Dorman"]})
    html = generate_description_html(product)
    assert "WNCPARTSLNGERS" in html
    assert "Vehicle Fitment" not in html
    product.fitment = [FitmentRow(year="1978", make="Chevrolet", model="C10")]
    html = generate_description_html(product)
    assert "Vehicle Fitment" in html
