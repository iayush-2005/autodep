import httpx  # AD003
import jinja2
import reqeusts  # AD004: a typo, and exactly what attackers hope for
import telnetlib  # AD006: removed from Python 3.13
import yaml  # AD001: the package is called PyYAML

print(httpx, jinja2, reqeusts, telnetlib, yaml)
