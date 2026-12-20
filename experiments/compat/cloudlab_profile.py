"""PI-only CloudLab profile for a fresh COMPAT pilot allocation.

Five to seven bare-metal Ubuntu nodes share an experiment Ethernet LAN. The profile
does not install packages, run Rabia, or start experiments. Review hardware
and image availability in the CloudLab portal before instantiating.
"""
import geni.portal as portal
import geni.rspec.pg as pg
import geni.rspec.emulab  # registers Emulab LAN extensions

# APT c6220 is the historical machine class; choose another homogeneous
# x86-64 class with sufficient physical cores if unavailable, and record it.
NODE_TYPE = "c6220"
IMAGE = "urn:publicid:IDN+emulab.net+image+emulab-ops//UBUNTU24-64-STD"
NODE_COUNT = 5  # Set to 7 for matched B0. node0 is always the controller.

request = portal.context.makeRequestRSpec()
lan = request.LAN("experiment-lan")
# Requested capacity per direction in kbit/s; not a measured link rate.
lan.setProperties(bandwidth=10_000_000)
for node_id in range(NODE_COUNT):
    node = request.RawPC(f"node{node_id}")
    node.hardware_type = NODE_TYPE
    node.disk_image = IMAGE
    interface = node.addInterface("experiment")
    interface.addAddress(pg.IPv4Address(f"10.10.1.{node_id + 1}", "255.255.255.0"))
    lan.addInterface(interface)

portal.context.printRequestRSpec()
