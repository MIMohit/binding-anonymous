// graphql-yoga single endpoint POST /graphql.
// Schema: >=2 query fields and >=2 mutations. Mutations change in-memory state so a
// confirming read-back is possible. Yoga's default graphqlEndpoint is /graphql.
import { createYoga, createSchema } from 'graphql-yoga';
import { createServer } from 'node:http';

// in-memory state
let balance = 100;
const execLog = []; // every resolver that actually ran (success), for ground-truth read-back
function note(field) { execLog.push({ t: new Date().toISOString(), field }); console.log(`RESOLVE ${field} balance=${balance}`); }

const schema = createSchema({
  typeDefs: /* GraphQL */ `
    type Query {
      ping: String!
      balance: Int!
      whoami: String!
    }
    type Mutation {
      deposit(amount: Int!): Int!
      withdraw(amount: Int!): Int!
      resetAll: String!
    }
  `,
  resolvers: {
    Query: {
      ping: () => { note('Query.ping'); return 'pong'; },
      balance: () => { note('Query.balance'); return balance; },
      whoami: () => { note('Query.whoami'); return 'alice'; },
    },
    Mutation: {
      deposit: (_p, { amount }) => { balance += amount; note('Mutation.deposit'); return balance; },
      withdraw: (_p, { amount }) => { balance -= amount; note('Mutation.withdraw'); return balance; },
      resetAll: () => { balance = 0; note('Mutation.resetAll'); return 'reset_ok'; },
    },
  },
});

const yoga = createYoga({ schema, graphqlEndpoint: '/graphql', landingPage: false });

const server = createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/_execlog') {
    res.writeHead(200, { 'content-type': 'application/json' });
    return res.end(JSON.stringify({ balance, execLog }));
  }
  return yoga(req, res);
});

const PORT = parseInt(process.env.PORT || '3003', 10);
server.listen(PORT, '0.0.0.0', () => console.log(`graphql-yoga listening on 0.0.0.0:${PORT}`));
