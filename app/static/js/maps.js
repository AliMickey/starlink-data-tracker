window.siteMaps = (function () {
  const colours = {
    ramp: ['#6aabf1', '#338ced', '#2370cd', '#1757ac', '#0e3d7e'],
    surface: '#f2f3f0',
    text: '#212529',
    style: 'https://tiles.openfreemap.org/styles/positron'
  };

  function palette() {
    return colours;
  }

  function colour(ramp, thresholds) {
    if (!thresholds) return ramp[2];
    return ['step', ['get', 'value'], ramp[0], thresholds[0], ramp[1], thresholds[1], ramp[2], thresholds[2], ramp[3], thresholds[3], ramp[4]];
  }

  function create(container, onStyle, bounds, options) {
    const map = new maplibregl.Map(Object.assign({
      container: container,
      style: colours.style,
      bounds: bounds || [[-165, -50], [180, 72]],
      fitBoundsOptions: { padding: 20 },
      minZoom: 1,
      maxZoom: 12,
      attributionControl: { compact: true }
    }, options));
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
    map.styleReady = false;
    map.on('style.load', function () {
      map.styleReady = true;
      onStyle(colours);
    });
    collapseAttribution(map);
    return map;
  }

  function collapseAttribution(map) {
    const interactions = ['dragstart', 'zoomstart', 'click'];
    let timer = null;
    function collapse() {
      clearTimeout(timer);
      interactions.forEach(function (type) { map.off(type, onInteraction); });
      const attribution = map.getContainer().querySelector('.maplibregl-ctrl-attrib');
      if (attribution) {
        attribution.classList.remove('maplibregl-compact-show');
        attribution.removeAttribute('open');
      }
    }
    function onInteraction(e) {
      if (e.originalEvent) collapse();
    }
    map.once('load', function () {
      timer = setTimeout(collapse, 5000);
      interactions.forEach(function (type) { map.on(type, onInteraction); });
    });
  }

  function hover(map, layer, source) {
    let hovered = null;
    function mark(id, state) {
      if (id !== null && map.getSource(source)) map.setFeatureState({ source: source, id: id }, { hover: state });
    }
    map.on('mousemove', layer, function (e) {
      const id = e.features[0].id;
      map.getCanvas().style.cursor = 'pointer';
      if (id === hovered) return;
      mark(hovered, false);
      hovered = id;
      mark(hovered, true);
    });
    map.on('mouseleave', layer, function () {
      map.getCanvas().style.cursor = '';
      mark(hovered, false);
      hovered = null;
    });
  }

  function firstLabel(map) {
    const layer = map.getStyle().layers.find(function (candidate) { return candidate.type === 'symbol'; });
    return layer ? layer.id : undefined;
  }

  function countryLabelsOnly(map, colours) {
    map.getStyle().layers.forEach(function (layer) {
      if (layer.type === 'symbol') {
        if (layer['source-layer'] === 'place' && layer.id.indexOf('country') !== -1) {
          map.setPaintProperty(layer.id, 'text-color', colours.text);
          map.setPaintProperty(layer.id, 'text-halo-color', colours.surface);
          map.setPaintProperty(layer.id, 'text-halo-width', 1.5);
        } else {
          map.setLayoutProperty(layer.id, 'visibility', 'none');
        }
      } else if (layer['source-layer'] === 'boundary' && /state|_3$/.test(layer.id)) {
        map.setLayoutProperty(layer.id, 'visibility', 'none');
      }
    });
  }

  function hoverOpacity(normal, hovered) {
    return ['case', ['boolean', ['feature-state', 'hover'], false], hovered, normal];
  }

  function legend(element, labels, swatchColours) {
    function render() {
      element.replaceChildren();
      const swatches = swatchColours ? swatchColours() : colours.ramp;
      (typeof labels === 'function' ? labels() : labels).forEach(function (label, index) {
        const item = document.createElement('span');
        const swatch = document.createElement('span');
        swatch.className = 'map-swatch';
        swatch.style.backgroundColor = swatches[index];
        item.append(swatch, document.createTextNode(label));
        element.append(item);
      });
    }
    render();
    return render;
  }

  function money(value, currency, formats) {
    const format = formats[currency] || {};
    const decimals = format.zeroDecimal || Number.isInteger(value) ? 0 : 2;
    const amount = value.toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
    if (!format.symbol) return amount + ' ' + currency;
    return format.suffix ? amount + ' ' + format.symbol : format.symbol + amount;
  }

  return { palette: palette, colour: colour, create: create, hover: hover, firstLabel: firstLabel, countryLabelsOnly: countryLabelsOnly, hoverOpacity: hoverOpacity, legend: legend, money: money };
})();
