import time
from concurrent import futures
import grpc
import bank_pb2 as pb
import bank_pb2_grpc as pbg

balance = {"v": 100}


class BankServicer(pbg.BankServicer):
    def GetBalance(self, request, context):
        print(f"RPC GetBalance balance={balance['v']}", flush=True)
        return pb.BalanceReply(balance=balance["v"], note="read")

    def ResetAll(self, request, context):
        balance["v"] = 0
        print(f"RPC ResetAll balance={balance['v']}", flush=True)
        return pb.BalanceReply(balance=balance["v"], note="reset_ok")


def serve():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    pbg.add_BankServicer_to_server(BankServicer(), server)
    server.add_insecure_port("0.0.0.0:50051")
    server.start()
    print("bank gRPC backend on 0.0.0.0:50051", flush=True)
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
