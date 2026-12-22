document.addEventListener('alpine:init', () => {
  Alpine.data('cloner', () => ({
    urlsText: '',
    conditionId: '1000',
    priceMarkup: 0,
    weightOverride: null,
    processImages: true,
    products: [],
    errors: [],
    loading: false,
    showDefaults: false,
    descriptionMode: 'rendered',
    defaults: {},

    init() {
      this.loadDefaults();
    },

    async loadDefaults() {
      const response = await fetch('/api/defaults');
      if (response.ok) {
        this.defaults = await response.json();
        if (this.defaults.condition_id) this.conditionId = this.defaults.condition_id;
        if (this.defaults.price_markup_percent !== undefined) this.priceMarkup = this.defaults.price_markup_percent;
      }
    },

    async saveDefaults() {
      const response = await fetch('/api/defaults', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(this.defaults),
      });
      if (!response.ok) alert('Could not save defaults');
    },

    async cloneUrls() {
      const urls = this.urlsText.split(/\n+/).map((value) => value.trim()).filter(Boolean);
      if (!urls.length) {
        alert('Paste at least one URL');
        return;
      }
      this.loading = true;
      this.errors = [];
      try {
        const response = await fetch('/api/clone', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            urls,
            condition_id: this.conditionId,
            price_markup_percent: this.priceMarkup,
            weight_override_oz: this.weightOverride,
            process_images: this.processImages,
          }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Clone request failed');
        this.products = data.products || [];
        this.errors = data.errors || [];
      } catch (error) {
        this.errors = [{ url: 'Request', error: String(error) }];
      } finally {
        this.loading = false;
      }
    },

    async exportCsv() {
      const response = await fetch('/api/export/csv', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ products: this.products, defaults: this.defaults }),
      });
      if (!response.ok) {
        alert('CSV export failed');
        return;
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'ebay_motors_listings.csv';
      link.click();
      URL.revokeObjectURL(url);
    },

    async publish(product) {
      if (!confirm(`Publish ${product.sku || product.title} live on eBay?`)) return;
      const response = await fetch('/api/publish', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ product, defaults: this.defaults }),
      });
      const data = await response.json();
      if (!response.ok) {
        alert(data.detail || 'Publish failed');
        return;
      }
      alert(`Published. Ack: ${data.ack || 'unknown'} Item ID: ${data.item_id || 'unknown'}`);
    },

    setSpecific(product, name, rawValue) {
      const values = rawValue.split('|').map((value) => value.trim()).filter(Boolean);
      if (values.length) product.specifics[name] = values;
      else delete product.specifics[name];
    },

    moveImage(product, index, direction) {
      const target = index + direction;
      if (target < 0 || target >= product.images.length) return;
      [product.images[index], product.images[target]] = [product.images[target], product.images[index]];
      product.images.forEach((image, position) => { image.index = position + 1; });
      product.image_urls = product.images.map((image) => image.source_url);
    },

    deleteImage(product, index) {
      product.images.splice(index, 1);
      product.images.forEach((image, position) => { image.index = position + 1; });
      product.image_urls = product.images.map((image) => image.source_url);
    },

    removeProduct(index) {
      this.products.splice(index, 1);
    },
  }));
});
