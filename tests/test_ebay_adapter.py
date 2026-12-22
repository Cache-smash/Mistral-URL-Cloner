from adapters.ebay import parse_get_item_response


SAMPLE_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<GetItemResponse xmlns="urn:ebay:api:SpeakCTM:member:III">
  <Ack>Success</Ack>
  <Item>
    <ItemID>123456789012</ItemID>
    <Title>Competitor Title With Store Name</Title>
    <PrimaryCategory><CategoryID>12345</CategoryID></PrimaryCategory>
    <ProductListingDetails><ProductReferenceID>epid-123</ProductReferenceID></ProductListingDetails>
    <PictureDetails>
      <PictureURL>https://i.ebayimg.com/images/g/abc/s-l500.jpg</PictureURL>
      <PictureURL>https://i.ebayimg.com/images/g/abc/logo.png</PictureURL>
    </PictureDetails>
    <ItemSpecifics>
      <NameValueList><Name>Brand</Name><Value>Dorman</Value></NameValueList>
      <NameValueList><Name>Manufacturer Part Number</Name><Value>90451</Value></NameValueList>
      <NameValueList><Name>UPC</Name><Value>00343012345</Value></NameValueList>
      <NameValueList><Name>Interchange Part Number</Name><Value>123456</Value></NameValueList>
      <NameValueList><Name>Interchange Part Number</Name><Value>789012</Value></NameValueList>
    </ItemSpecifics>
    <ItemCompatibilityList>
      <Compatibility>
        <Year>1978</Year><Make>Chevy</Make><Model>C10</Model>
        <Trim>Custom</Trim><Engine>350ci</Engine><Notes>Driver side</Notes>
      </Compatibility>
    </ItemCompatibilityList>
    <Seller><UserID>competitor-store</UserID></Seller>
    <Description><![CDATA[<p>Competitor HTML</p>]]></Description>
  </Item>
</GetItemResponse>
"""


def test_parse_get_item_response_scrubs_metadata():
    product = parse_get_item_response(SAMPLE_XML, "https://www.ebay.com/itm/123456789012")
    assert product.category_id == "12345"
    assert product.epid == "epid-123"
    assert product.brand == "Dorman"
    assert product.mpn == "90451"
    assert product.upc == "00343012345"
    assert product.sku == "Dorman-90451_01"
    assert product.image_urls == ["https://i.ebayimg.com/images/g/abc/s-l1600.jpg"]
    assert product.fitment[0].make == "Chevy"
    assert "competitor-store" not in str(product.model_dump())
    assert "Competitor HTML" not in str(product.model_dump())
