package rabbitmq

import amqp "github.com/rabbitmq/amqp091-go"

type traceCarrier amqp.Table

func (c traceCarrier) Get(key string) string {
	value, _ := c[key].(string)

	return value
}

func (c traceCarrier) Set(key, value string) {
	c[key] = value
}

func (c traceCarrier) Keys() []string {
	keys := make(
		[]string,
		0,
		len(c),
	)

	for key := range c {
		keys = append(keys, key)
	}

	return keys
}
