const exposes = require('zigbee-herdsman-converters/lib/exposes');
const e = exposes.presets;
const ea = exposes.access;

const CUSTOM_METER_CLUSTER = '65281';
const ATTR_VOLTAGE = 0x0001;
const ATTR_CURRENT = 0x0002;

const fzLocal = {
    voltage: {
        cluster: CUSTOM_METER_CLUSTER,
        type: ['attributeReport', 'readResponse'],
        convert: (model, msg, publish, options, meta) => {
            const raw = msg.data[ATTR_VOLTAGE] ?? msg.data[1] ?? msg.data.voltage_measurement;
            if (raw === undefined || raw === 0xFFFF) {
                return undefined;
            }

            // Якщо потрібно перевести з мВ у В: Math.round((raw / 1000) * 100) / 100
            return {
                voltage: raw,
            };
        },
    },

    current: {
        cluster: CUSTOM_METER_CLUSTER,
        type: ['attributeReport', 'readResponse'],
        convert: (model, msg, publish, options, meta) => {
            const raw = msg.data[ATTR_CURRENT] ?? msg.data[2] ?? msg.data.current_measurement;
            if (raw === undefined || raw === 0xFFFF) {
                return undefined;
            }

            // Якщо потрібно перевести з мА у А: Math.round((raw / 1000) * 100) / 100
            return {
                current: raw,
            };
        },
    },
};

const definition = {
    zigbeeModel: ['SmartMeter_v0'],
    model: 'SmartMeter_v0',
    vendor: 'ESV',
    description: 'Лічильник напруги та струму',

    fromZigbee: [
        fzLocal.voltage,
        fzLocal.current,
    ],

    toZigbee: [],

    exposes: [
        e.numeric('voltage', ea.STATE)
            .withUnit('mV')
            .withDescription('Виміряна напруга'),

        e.numeric('current', ea.STATE)
            .withUnit('mA')
            .withDescription('Виміряний струм'),
    ],
};

module.exports = definition;
