package fixture

import org.openjdk.jmh.annotations._

@State(Scope.Thread)
@Fork(3)
class GoodBench {
  @Param(Array("10"))
  var size: Int = _

  @Benchmark
  def sum(): Int = (0 until size).sum
}
